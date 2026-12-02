"""Collect daily provider prices, actions, benchmarks, and the trading calendar.

Phase: 1 | Requirements: F3, N3, N4, N7
In: BSE announcement universe, dated BSE security master, and a configured date range.
Out: immutable raw batches and ticker/year-partitioned OHLCV with Close and Adj Close.
Rule: Keep source responses, refresh recent overlaps, and use BSE actions to detect split refreshes.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd

from tremor.common.io import write_raw_json
from tremor.core.cancellation import check_cancelled
from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.ingest.bse_client import BSEClient, BSEFactory
from tremor.ingest.master import MASTER_COLUMNS
from tremor.ingest.price_checks import (
    filter_off_calendar_zero_volume_prices,
    prune_stored_off_calendar_zero_volume_prices,
    run_price_checks,
)
from tremor.ingest.providers import create_price_provider
from tremor.ingest.providers.base import (
    DAILY_PRICE_COLUMNS,
    BatchPriceProvider,
    PriceProvider,
)
from tremor.ingest.providers.indianapi_provider import IndianAPIProvider
from tremor.ingest.providers.yfinance_provider import (
    YahooDownloader,
    YFinanceProvider,
)
from tremor.ingest.providers.yfinance_provider import (
    _extract_ticker_frame as _extract_ticker_frame,
)
from tremor.ingest.ticker_mapping import TICKER_MAP_COLUMNS, build_ticker_map

log = get_logger(__name__)
PRICE_COLUMNS = [
    "date",
    "ticker",
    "open",
    "high",
    "low",
    "close",
    "adj_close",
    "volume",
    "price_ticker",
    "price_exchange",
    "source",
    "fetched_at",
]
YAHOO_ACTION_COLUMNS = [
    "ticker",
    "price_ticker",
    "ex_date",
    "action_type",
    "value",
    "fetched_at",
    "source",
]
_IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class _DownloadRequest:
    ticker: str
    price_ticker: str
    price_exchange: str
    start: date
    benchmark: bool = False


@dataclass(frozen=True)
class _DownloadResult:
    prices: pd.DataFrame
    actions: pd.DataFrame
    fetched_at: datetime


def _atomic_parquet(frame: pd.DataFrame, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".price-", suffix=".parquet", dir=destination.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        frame.to_parquet(temporary_path, index=False)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def _load_master(cfg: TremorConfig) -> pd.DataFrame:
    path = Path(cfg.paths.data_interim) / "master" / "securities.parquet"
    if not path.exists():
        raise FileNotFoundError("Run build_company_master before collecting prices")
    master = pd.read_parquet(path)
    if not set(MASTER_COLUMNS).issubset(master.columns):
        raise ValueError(f"Company master is missing required columns: {MASTER_COLUMNS}")
    return master


def select_universe(cfg: TremorConfig, *, limit: int | None = None) -> pd.DataFrame:
    """Select announcement scrip codes intersected with the latest saved master snapshot."""
    if cfg.data.universe != "announcements":
        raise ValueError(f"Unsupported data.universe selection: {cfg.data.universe!r}")
    master = _load_master(cfg)
    announcement_parts = sorted(
        (Path(cfg.paths.data_interim) / "announcements").glob("month=*/part.parquet")
    )
    if not announcement_parts:
        raise FileNotFoundError("No stored announcements are available to derive the universe")
    announcements = pd.concat(
        [pd.read_parquet(part, columns=["scrip_code"]) for part in announcement_parts],
        ignore_index=True,
    )
    counts = (
        announcements["scrip_code"]
        .dropna()
        .astype(str)
        .value_counts()
        .rename_axis("scrip_code")
        .reset_index(name="announcement_count")
    )
    master["scrip_code"] = master["scrip_code"].astype(str)
    latest_snapshot = pd.to_datetime(master["snapshot_date"]).max()
    latest_master = master.loc[pd.to_datetime(master["snapshot_date"]) == latest_snapshot]
    universe = counts.merge(latest_master, on="scrip_code", how="inner")
    universe = universe.sort_values(
        ["announcement_count", "scrip_code"], ascending=[False, True], kind="stable"
    )
    if limit is not None:
        if limit < 1:
            raise ValueError("limit must be >= 1")
        universe = universe.head(limit)
    log.info(
        "Derived price universe from announcements and BSE master",
        extra={"ctx": {"announcement_codes": len(counts), "matched_companies": len(universe)}},
    )
    return universe.reset_index(drop=True)


def _resolve_universe(
    cfg: TremorConfig, tickers: list[str] | None, *, limit: int | None = None
) -> pd.DataFrame:
    if tickers is None:
        return select_universe(cfg, limit=limit)
    master = _load_master(cfg)
    master["scrip_code"] = master["scrip_code"].astype(str)
    latest_snapshot = pd.to_datetime(master["snapshot_date"]).max()
    master = master.loc[pd.to_datetime(master["snapshot_date"]) == latest_snapshot]
    requested = {str(ticker) for ticker in tickers}
    selected = master.loc[
        master["scrip_code"].isin(requested) | master["symbol"].astype(str).isin(requested)
    ]
    unresolved = (
        requested - set(selected["scrip_code"].astype(str)) - set(selected["symbol"].astype(str))
    )
    if unresolved:
        raise ValueError(f"Requested ticker values are not in the BSE master: {sorted(unresolved)}")
    return selected.drop_duplicates("scrip_code").reset_index(drop=True)


def _read_stored_ticker_prices(cfg: TremorConfig, ticker: str) -> pd.DataFrame:
    partition = quote(ticker, safe="")
    paths = sorted(
        (Path(cfg.paths.data_interim) / "prices" / f"ticker={partition}").glob(
            "year=*/part.parquet"
        )
    )
    if not paths:
        return pd.DataFrame(columns=PRICE_COLUMNS)
    return pd.concat([pd.read_parquet(path) for path in paths], ignore_index=True)


def _read_action_history(cfg: TremorConfig) -> pd.DataFrame:
    directory = Path(cfg.paths.data_interim) / "corporate_actions"
    paths = [
        directory / "bse_actions.parquet",
        directory / "yfinance_actions.parquet",
    ]
    frames = [pd.read_parquet(path) for path in paths if path.exists()]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def _has_recent_split_or_bonus(
    actions: pd.DataFrame, scrip_code: str, end: date, window_days: int
) -> bool:
    if actions.empty or "ex_date" not in actions.columns:
        return False
    date_values = pd.to_datetime(actions["ex_date"], errors="coerce").dt.date
    relevant_code = pd.Series(False, index=actions.index)
    for column in ("scrip_code", "ticker"):
        if column in actions.columns:
            relevant_code |= actions[column].astype(str).eq(scrip_code)
    types = (
        actions["action_type"].astype(str).str.casefold()
        if "action_type" in actions.columns
        else pd.Series("", index=actions.index)
    )
    purpose = (
        actions["purpose"].astype(str).str.casefold()
        if "purpose" in actions.columns
        else pd.Series("", index=actions.index)
    )
    is_split_or_bonus = types.isin({"split", "bonus"}) | purpose.str.contains(
        "split|bonus", regex=True
    )
    cutoff = end - timedelta(days=window_days)
    return bool(
        (relevant_code & is_split_or_bonus & date_values.ge(cutoff) & date_values.le(end)).any()
    )


def _start_for_ticker(
    cfg: TremorConfig, ticker: str, start: date, end: date, actions: pd.DataFrame
) -> date:
    if _has_recent_split_or_bonus(actions, ticker, end, cfg.prices.recent_action_full_refresh_days):
        log.info(
            "Recent split or bonus found; requesting full price history",
            extra={"ctx": {"ticker": ticker, "start": start.isoformat(), "end": end.isoformat()}},
        )
        return start
    stored = _read_stored_ticker_prices(cfg, ticker)
    if stored.empty:
        return start
    latest = cast(date, pd.to_datetime(stored["date"]).dt.date.max())
    return max(start, latest - timedelta(days=cfg.prices.overlap_days))


def _batches(
    cfg: TremorConfig,
    requests_to_download: list[_DownloadRequest],
    end: date,
    provider: PriceProvider,
    source: str,
) -> dict[str, _DownloadResult]:
    grouped: dict[date, list[_DownloadRequest]] = defaultdict(list)
    for item in requests_to_download:
        grouped[item.start].append(item)

    results: dict[str, _DownloadResult] = {}
    for start in sorted(grouped):
        items = grouped[start]
        for offset in range(0, len(items), cfg.data.batch_size):
            check_cancelled()
            batch = items[offset : offset + cfg.data.batch_size]
            if isinstance(provider, BatchPriceProvider):
                provider_frames = provider.get_daily_prices_batch(
                    [item.price_ticker for item in batch], start, end
                )
            else:
                provider_frames = {
                    item.price_ticker: provider.get_daily_prices(item.price_ticker, start, end)
                    for item in batch
                }
            for item in batch:
                bars = provider_frames.get(item.price_ticker)
                if bars is None:
                    bars = pd.DataFrame(columns=DAILY_PRICE_COLUMNS)
                missing = set(DAILY_PRICE_COLUMNS) - set(bars.columns)
                if missing:
                    raise ValueError(
                        f"Price provider {source!r} is missing standard columns: {sorted(missing)}"
                    )
                bars = bars.loc[:, DAILY_PRICE_COLUMNS].copy()
                bars["date"] = bars["date"].map(_as_plain_date)
                bars = bars.loc[bars["date"].between(item.start, end)].copy()
                fetched_at = (
                    provider.last_fetched_at
                    if isinstance(provider, YFinanceProvider)
                    and provider.last_fetched_at is not None
                    else datetime.now(ZoneInfo(cfg.market.timezone))
                )
                bars["ticker"] = item.ticker
                bars["price_ticker"] = item.price_ticker
                bars["price_exchange"] = item.price_exchange
                bars["source"] = source
                bars["fetched_at"] = fetched_at
                price_frame = bars[PRICE_COLUMNS]

                actions = (
                    provider.pop_actions(item.price_ticker)
                    if isinstance(provider, BatchPriceProvider)
                    else pd.DataFrame(columns=["ex_date", "action_type", "value"])
                )
                if not actions.empty:
                    actions = actions.assign(
                        ticker=item.ticker,
                        price_ticker=item.price_ticker,
                        fetched_at=fetched_at,
                        source=source,
                    )
                    actions = actions[YAHOO_ACTION_COLUMNS]
                results[item.ticker] = _DownloadResult(price_frame, actions, fetched_at)
    return results


def _persist_prices(cfg: TremorConfig, frame: pd.DataFrame) -> None:
    if frame.empty:
        return
    directory = Path(cfg.paths.data_interim) / "prices"
    year_values = frame["date"].map(lambda value: _as_plain_date(value).year)
    for (ticker, year), incoming in frame.groupby(
        [frame["ticker"].astype(str), year_values], sort=True
    ):
        ticker_dir = quote(str(ticker), safe="")
        destination = directory / f"ticker={ticker_dir}" / f"year={year}" / "part.parquet"
        if destination.exists():
            existing = pd.read_parquet(destination)
            combined = pd.concat([existing, incoming], ignore_index=True)
        else:
            combined = incoming.copy()
        combined["date"] = combined["date"].map(_as_plain_date)
        combined = combined.sort_values("fetched_at", kind="stable").drop_duplicates(
            ["ticker", "date"], keep="last"
        )
        _atomic_parquet(combined[PRICE_COLUMNS], destination)


def _as_plain_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return cast(date, pd.Timestamp(value).date())


def _save_yfinance_actions(cfg: TremorConfig, actions: pd.DataFrame) -> None:
    if actions.empty:
        return
    destination = Path(cfg.paths.data_interim) / "corporate_actions" / "yfinance_actions.parquet"
    if destination.exists():
        existing = pd.read_parquet(destination)
        actions = pd.concat([existing, actions], ignore_index=True)
    actions["ex_date"] = actions["ex_date"].map(_as_plain_date)
    actions = actions.sort_values("fetched_at", kind="stable").drop_duplicates(
        ["ticker", "ex_date", "action_type", "value"], keep="last"
    )
    _atomic_parquet(actions[YAHOO_ACTION_COLUMNS], destination)


def _save_ticker_map(
    cfg: TremorConfig,
    companies: pd.DataFrame,
    chosen: Mapping[str, tuple[str, str]],
    no_data: set[str],
    attempted_tickers: Mapping[str, list[str]],
    provider_source: str,
) -> pd.DataFrame:
    destination = Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet"
    if not destination.exists():
        raise FileNotFoundError("Ticker map must be built before saving price results")
    mapping = pd.read_parquet(destination)
    missing_columns = set(TICKER_MAP_COLUMNS) - set(mapping.columns)
    if missing_columns:
        raise ValueError(f"Ticker map is missing required columns: {sorted(missing_columns)}")
    fetched_at = datetime.now(ZoneInfo(cfg.market.timezone))
    codes = set(companies["scrip_code"].astype(str))
    for index in mapping.index[mapping["scrip_code"].astype(str).isin(codes)]:
        code = str(mapping.at[index, "scrip_code"])
        selected = chosen.get(code)
        if selected is not None:
            price_ticker, price_exchange = selected
            mapping.at[index, "price_ticker"] = price_ticker
            mapping.at[index, "price_exchange"] = price_exchange
            mapping.at[index, "status"] = "ok"
            mapping.at[index, "no_price_source_reason"] = None
            if price_exchange == "BSE":
                mapping.at[index, "mapping_method"] = "bo_scrip"
                mapping.at[index, "validated"] = True
        elif code in no_data:
            prior_reason = mapping.at[index, "no_price_source_reason"]
            attempted = list(dict.fromkeys(attempted_tickers.get(code, [])))
            provider_label = {"yfinance": "Yahoo", "indianapi": "IndianAPI"}.get(
                provider_source, provider_source
            )
            reason = f"{provider_label} returned no price rows for " + ", ".join(attempted)
            if isinstance(prior_reason, str) and prior_reason:
                reason = f"{prior_reason}; {reason}"
            mapping.at[index, "price_ticker"] = None
            mapping.at[index, "price_exchange"] = None
            mapping.at[index, "mapping_method"] = "none"
            mapping.at[index, "validated"] = False
            mapping.at[index, "status"] = "no_price_source"
            mapping.at[index, "no_price_source_reason"] = reason
        mapping.at[index, "fetched_at"] = fetched_at
    _atomic_parquet(mapping[TICKER_MAP_COLUMNS], destination)
    missing_codes = sorted(no_data)
    if missing_codes:
        log.error(
            "No price data for companies after validated ticker attempts",
            extra={"ctx": {"provider": provider_source, "scrip_codes": missing_codes}},
        )
    log.info(
        "Saved validated company price ticker mapping",
        extra={
            "ctx": {
                "companies": len(codes),
                "fallbacks": int(
                    mapping.loc[mapping["scrip_code"].astype(str).isin(codes), "mapping_method"]
                    .eq("symbol_fallback")
                    .sum()
                ),
                "no_data": len(missing_codes),
                "path": str(destination),
            }
        },
    )
    return mapping


def _ensure_ticker_map(cfg: TremorConfig, companies: pd.DataFrame) -> pd.DataFrame:
    """Keep the saved full-master map while adding any newly selected companies."""
    destination = Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet"
    requested = set(companies["scrip_code"].astype(str))
    if not destination.exists():
        return build_ticker_map(cfg, companies)

    existing = pd.read_parquet(destination)
    if not set(TICKER_MAP_COLUMNS).issubset(existing.columns):
        raise ValueError(f"Ticker map is missing required columns: {TICKER_MAP_COLUMNS}")
    missing = requested - set(existing["scrip_code"].astype(str))
    if missing:
        additions = build_ticker_map(
            cfg,
            companies.loc[companies["scrip_code"].astype(str).isin(missing)],
            persist=False,
        )
        existing = pd.concat([existing, additions], ignore_index=True)
        existing = existing.drop_duplicates("scrip_code", keep="last")
        _atomic_parquet(existing[TICKER_MAP_COLUMNS], destination)
    return existing


def _load_existing_ticker_map(cfg: TremorConfig) -> pd.DataFrame:
    path = Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet"
    return pd.read_parquet(path) if path.exists() else pd.DataFrame()


def _indianapi_ticker(mapping: pd.Series) -> str:
    ticker = mapping.get("nse_symbol")
    if isinstance(ticker, str) and ticker:
        return ticker
    company_name = mapping.get("company_name_bse")
    if isinstance(company_name, str) and company_name:
        return company_name
    raise ValueError("IndianAPI requires an observed NSE symbol or BSE company name")


def _build_company_requests(
    cfg: TremorConfig,
    companies: pd.DataFrame,
    start: date,
    end: date,
    actions: pd.DataFrame,
    mode: Literal["backfill", "incremental"],
    *,
    prefer_nse_isin: bool = False,
) -> tuple[list[_DownloadRequest], dict[str, list[str]]]:
    saved_mapping = _load_existing_ticker_map(cfg)
    if saved_mapping.empty:
        raise FileNotFoundError("Build the validated ticker map before collecting prices")
    mapped_by_code = (
        saved_mapping.drop_duplicates("scrip_code", keep="last")
        .assign(scrip_code=lambda frame: frame["scrip_code"].astype(str))
        .set_index("scrip_code")
    )
    requests_to_download: list[_DownloadRequest] = []
    alternatives: dict[str, list[str]] = {}
    for company in companies.to_dict("records"):
        code = str(company["scrip_code"])
        if code not in mapped_by_code.index:
            raise ValueError(f"Ticker map has no row for BSE scrip code {code}")
        mapped = mapped_by_code.loc[code]
        method = str(mapped["mapping_method"])
        mapped_ticker = mapped["price_ticker"]
        mapped_exchange = mapped["price_exchange"]
        bse_ticker = f"{code}{cfg.prices.bse_suffix}"
        nse_symbol = mapped["nse_symbol"]
        if prefer_nse_isin and isinstance(nse_symbol, str) and nse_symbol:
            first = f"{nse_symbol}{cfg.prices.nse_suffix}"
            first_exchange = "NSE"
            method = "isin_nse"
        elif isinstance(mapped_ticker, str) and mapped_ticker:
            first = mapped_ticker
            first_exchange = str(mapped_exchange)
        else:
            first = bse_ticker
            first_exchange = "BSE"

        if method in {"isin_nse", "symbol_fallback"} and first_exchange == "NSE":
            alternatives[code] = [bse_ticker, "BSE"]
        else:
            alternatives[code] = []
        fetch_start = (
            start if mode == "backfill" else _start_for_ticker(cfg, code, start, end, actions)
        )
        requests_to_download.append(
            _DownloadRequest(
                ticker=code,
                price_ticker=first,
                price_exchange=first_exchange,
                start=fetch_start,
            )
        )
    return requests_to_download, alternatives


def _download_with_results(
    cfg: TremorConfig,
    requests_to_download: list[_DownloadRequest],
    end: date,
    provider: PriceProvider,
    source: str,
    price_frames: list[pd.DataFrame],
    action_frames: list[pd.DataFrame],
) -> dict[str, _DownloadRequest]:
    result_map = _batches(cfg, requests_to_download, end, provider, source)
    successes: dict[str, _DownloadRequest] = {}
    for request in requests_to_download:
        result = result_map.get(request.ticker)
        if result is None or result.prices.empty:
            log.warning(
                "Price provider returned no rows",
                extra={
                    "ctx": {
                        "provider": source,
                        "ticker": request.ticker,
                        "price_ticker": request.price_ticker,
                        "exchange": request.price_exchange,
                    }
                },
            )
            continue
        price_frames.append(result.prices)
        if not result.actions.empty:
            action_frames.append(result.actions)
        successes[request.ticker] = request
    return successes


def _write_ticker_map(
    cfg: TremorConfig,
    companies: pd.DataFrame,
    chosen: Mapping[str, tuple[str, str]],
    no_data: set[str],
    attempted_tickers: Mapping[str, list[str]],
    provider_source: str,
) -> pd.DataFrame:
    return _save_ticker_map(cfg, companies, chosen, no_data, attempted_tickers, provider_source)


def _bse_archive_dates(cfg: TremorConfig) -> set[date]:
    archive_paths = sorted(
        (Path(cfg.paths.data_raw) / "bse_index").glob("index=*/from=*/to=*/*.csv")
    )
    dates: set[date] = set()
    for path in archive_paths:
        archive = pd.read_csv(path, encoding="utf-8-sig")
        if "Date" not in archive.columns:
            raise ValueError(f"Official BSE index archive is missing Date: {path}")
        dates.update(pd.to_datetime(archive["Date"], format="%d-%B-%Y", errors="raise").dt.date)
    return dates


def _save_calendar(cfg: TremorConfig, *, current_day: date | None = None) -> pd.DataFrame:
    """Save union of official BSE archive and Nifty 50 dates, excluding today's session."""
    nsei = _read_stored_ticker_prices(cfg, "^NSEI")
    bse_dates = _bse_archive_dates(cfg)
    dates = set(bse_dates)
    if not nsei.empty:
        dates.update(_as_plain_date(value) for value in nsei["date"].dropna())
    today = current_day or datetime.now(ZoneInfo(cfg.market.timezone)).date()
    dates = {day for day in dates if day < today}
    calendar = pd.DataFrame({"date": sorted(dates)})
    _atomic_parquet(
        calendar,
        Path(cfg.paths.data_interim) / "calendar" / "trading_days.parquet",
    )
    log.info(
        "Saved BSE archive and NSE 50 trading calendar",
        extra={
            "ctx": {
                "rows": len(calendar),
                "bse_archive_dates": len(bse_dates),
                "nsei_rows": len(nsei),
                "excluded_current_day": today.isoformat(),
            }
        },
    )
    return calendar


def collect_prices(
    cfg: TremorConfig,
    tickers: list[str] | None = None,
    start: date | None = None,
    end: date | None = None,
    *,
    downloader: YahooDownloader | None = None,
    provider: PriceProvider | None = None,
    limit: int | None = None,
    include_benchmarks: bool = True,
    mode: Literal["backfill", "incremental"] = "incremental",
    prefer_nse_isin: bool = False,
) -> pd.DataFrame:
    """Fetch prices through the configured provider using the validated ticker map.

    With ``tickers=None``, the universe is the intersection of announcement scrip codes and the
    latest saved BSE master snapshot. ``start`` and ``end`` are inclusive dates.
    """
    start_date = start or cfg.price_start_date
    end_date = end or cfg.data.end_date
    if end_date < start_date:
        raise ValueError("end must not be before start")
    if provider is not None and downloader is not None:
        raise ValueError("Pass either a PriceProvider or a yfinance downloader, not both")
    active_provider = provider or create_price_provider(cfg, downloader=downloader)
    provider_source = (
        "yfinance"
        if isinstance(active_provider, YFinanceProvider)
        else "indianapi"
        if isinstance(active_provider, IndianAPIProvider)
        else cfg.data.price_source
    )
    benchmark_provider = (
        active_provider if provider_source == "yfinance" else create_price_provider(cfg, "yfinance")
    )
    if mode == "backfill" and provider is None and downloader is None:
        for candidate_provider in (active_provider, benchmark_provider):
            if isinstance(candidate_provider, YFinanceProvider):
                candidate_provider.resume_backfill = True

    companies = _resolve_universe(cfg, tickers, limit=limit)
    _ensure_ticker_map(cfg, companies)
    action_history = _read_action_history(cfg)
    primary_requests, alternatives = _build_company_requests(
        cfg, companies, start_date, end_date, action_history, mode, prefer_nse_isin=prefer_nse_isin
    )
    if provider_source == "indianapi":
        saved_mapping = _load_existing_ticker_map(cfg).set_index("scrip_code")
        primary_requests = [
            _DownloadRequest(
                request.ticker,
                _indianapi_ticker(saved_mapping.loc[request.ticker]),
                "NSE",
                request.start,
            )
            for request in primary_requests
        ]
        alternatives = {str(code): [] for code in companies["scrip_code"]}

    company_requests = list(primary_requests)
    benchmark_names = (
        list(dict.fromkeys([cfg.market.benchmark, *cfg.market.benchmarks]))
        if include_benchmarks
        else []
    )
    benchmark_requests: list[_DownloadRequest] = []
    for benchmark in benchmark_names:
        fetch_start = (
            start_date
            if mode == "backfill"
            else _start_for_ticker(cfg, benchmark, start_date, end_date, action_history)
        )
        benchmark_requests.append(
            _DownloadRequest(
                ticker=benchmark,
                price_ticker=benchmark,
                price_exchange="INDEX",
                start=fetch_start,
                benchmark=True,
            )
        )
    requests_to_download = [*company_requests, *benchmark_requests]

    price_frames: list[pd.DataFrame] = []
    action_frames: list[pd.DataFrame] = []
    chosen: dict[str, tuple[str, str]] = {}
    if benchmark_provider is active_provider:
        first_successes = _download_with_results(
            cfg,
            requests_to_download,
            end_date,
            active_provider,
            provider_source,
            price_frames,
            action_frames,
        )
    else:
        first_successes = _download_with_results(
            cfg,
            company_requests,
            end_date,
            active_provider,
            provider_source,
            price_frames,
            action_frames,
        )
        first_successes.update(
            _download_with_results(
                cfg,
                benchmark_requests,
                end_date,
                benchmark_provider,
                "yfinance",
                price_frames,
                action_frames,
            )
        )
    for ticker, request in first_successes.items():
        if not request.benchmark:
            chosen[ticker] = (request.price_ticker, request.price_exchange)

    company_codes = set(companies["scrip_code"].astype(str))
    unresolved = company_codes - set(chosen)
    fallback_requests: list[_DownloadRequest] = []
    for company in companies.to_dict("records"):
        code = str(company["scrip_code"])
        if code not in unresolved:
            continue
        fallback = alternatives[code]
        if fallback:
            fallback_ticker, fallback_exchange = fallback
            primary = next(item for item in primary_requests if item.ticker == code)
            fallback_requests.append(
                _DownloadRequest(code, fallback_ticker, fallback_exchange, primary.start)
            )
    fallback_successes = _download_with_results(
        cfg,
        fallback_requests,
        end_date,
        active_provider,
        provider_source,
        price_frames,
        action_frames,
    )
    for ticker, request in fallback_successes.items():
        chosen[ticker] = (request.price_ticker, request.price_exchange)
    unresolved = company_codes - set(chosen)

    failed_benchmarks = [
        request
        for request in requests_to_download
        if request.benchmark and request.ticker not in first_successes
    ]
    retry_requests: list[_DownloadRequest] = []
    for code in sorted(unresolved):
        primary = next(item for item in primary_requests if item.ticker == code)
        retry_requests.append(primary)
        fallback_request = next((item for item in fallback_requests if item.ticker == code), None)
        if fallback_request is not None:
            retry_requests.append(fallback_request)
    retry_requests.extend(failed_benchmarks)
    if retry_requests:
        log.warning(
            "Retrying missing price tickers at end of run",
            extra={"ctx": {"tickers": [item.price_ticker for item in retry_requests]}},
        )
        for retry_request in retry_requests:
            if not retry_request.benchmark and retry_request.ticker in chosen:
                continue
            retry_provider = benchmark_provider if retry_request.benchmark else active_provider
            retry_source = "yfinance" if retry_request.benchmark else provider_source
            retried = _download_with_results(
                cfg,
                [retry_request],
                end_date,
                retry_provider,
                retry_source,
                price_frames,
                action_frames,
            )
            for ticker, request in retried.items():
                if not request.benchmark:
                    chosen[ticker] = (request.price_ticker, request.price_exchange)
        unresolved = company_codes - set(chosen)

    no_data = set(unresolved)
    attempted_tickers: dict[str, list[str]] = defaultdict(list)
    for request in requests_to_download:
        if not request.benchmark:
            attempted_tickers[request.ticker].append(request.price_ticker)
    for request in fallback_requests:
        attempted_tickers[request.ticker].append(request.price_ticker)
    for request in retry_requests:
        if not request.benchmark:
            attempted_tickers[request.ticker].append(request.price_ticker)
    observed_prices = (
        pd.concat(price_frames, ignore_index=True)
        if price_frames
        else pd.DataFrame(columns=PRICE_COLUMNS)
    )
    if provider_source == "indianapi" and not observed_prices.empty:
        company_rows = observed_prices.loc[observed_prices["source"] == "indianapi"]
        missing_fields = [
            field
            for field in ("open", "high", "low", "adj_close", "volume")
            if field in company_rows and company_rows[field].isna().all()
        ]
        if missing_fields:
            raise ValueError(
                "IndianAPI historical data cannot populate complete OHLCV/adjusted-close bars; "
                f"missing fields: {missing_fields}. Use it for cross-checking only."
            )
    _write_ticker_map(cfg, companies, chosen, no_data, attempted_tickers, provider_source)
    all_prices = observed_prices
    if not observed_prices.empty:
        all_prices = observed_prices.drop_duplicates(["ticker", "date"], keep="last").reset_index(
            drop=True
        )
        _persist_prices(cfg, all_prices)
    if action_frames:
        _save_yfinance_actions(cfg, pd.concat(action_frames, ignore_index=True))
    calendar = _save_calendar(cfg)
    observed_for_quality, _ = filter_off_calendar_zero_volume_prices(observed_prices, calendar)
    dropped_price_rows = prune_stored_off_calendar_zero_volume_prices(cfg, calendar)
    all_prices, _ = filter_off_calendar_zero_volume_prices(all_prices, calendar)
    quality = run_price_checks(
        cfg,
        trading_calendar=calendar,
        observed_prices=observed_for_quality,
        dropped_price_rows=dropped_price_rows,
        calendar_start=start_date,
        calendar_end=end_date,
    )
    log.info(
        "Price collection finished",
        extra={
            "ctx": {
                "provider": provider_source,
                "start": start_date.isoformat(),
                "end": end_date.isoformat(),
                "companies": len(companies),
                "rows": len(all_prices),
                "no_data": sorted(no_data),
                "benchmarks": benchmark_names,
                "quality_flags": len(quality),
            }
        },
    )
    return all_prices


def collect_bse_index_prices(
    cfg: TremorConfig,
    index_name: str,
    start: date,
    end: date,
    *,
    client_factory: BSEFactory | None = None,
) -> pd.DataFrame:
    """Fetch and normalize BSE daily index data as an independent benchmark comparison."""
    if end < start:
        raise ValueError("end must not be before start")
    raw_base = Path(cfg.paths.data_raw) / "bse_index" / f"index={quote(index_name, safe='')}"
    names_path = Path(cfg.paths.data_raw) / "bse_index" / "index_names.json"
    csv_path: Path | None
    client = BSEClient(cfg, client_factory=client_factory)
    with client:
        if names_path.exists():
            envelope, names_fetched_at = _read_bse_raw_json(names_path)
            names_response = envelope
        else:
            names_response = client.index_names()
            names_fetched_at = datetime.now(ZoneInfo(cfg.market.timezone))
            write_raw_json(
                names_path,
                names_response,
                {"method": "fetchIndexNames"},
                fetched_at=names_fetched_at,
            )
        table = names_response.get("Table") if isinstance(names_response, dict) else None
        if not isinstance(table, list):
            raise ValueError("BSE fetchIndexNames response is missing its observed Table list")
        matches = [
            row
            for row in table
            if isinstance(row, dict)
            and (
                row.get("Indx_cd") == index_name
                or str(row.get("shortalias", "")).casefold() == index_name.casefold()
            )
        ]
        if len(matches) != 1:
            raise ValueError(f"BSE index name {index_name!r} has {len(matches)} exact matches")
        index_code = matches[0].get("Indx_cd")
        if not isinstance(index_code, str) or not index_code:
            raise ValueError("BSE index name response is missing observed Indx_cd")
        raw_folder = raw_base / f"from={start.isoformat()}" / f"to={end.isoformat()}"
        raw_folder.mkdir(parents=True, exist_ok=True)
        csv_paths = sorted(raw_folder.glob("*.csv"))
        if csv_paths:
            csv_path = csv_paths[0]
            metadata_path = csv_path.with_suffix(csv_path.suffix + ".json")
            if metadata_path.exists():
                _, fetched_at = _read_bse_raw_json(metadata_path)
            else:
                fetched_at = names_fetched_at
        else:
            csv_path = client.historical_index_data(index_code, start, end, raw_folder)
            fetched_at = datetime.now(ZoneInfo(cfg.market.timezone))
    if csv_path is None:
        log.warning(
            "BSE returned no historical index file",
            extra={
                "ctx": {"index": index_code, "start": start.isoformat(), "end": end.isoformat()}
            },
        )
        return pd.DataFrame(columns=PRICE_COLUMNS)
    metadata_path = csv_path.with_suffix(csv_path.suffix + ".json")
    if not metadata_path.exists():
        digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
        write_raw_json(
            metadata_path,
            {"response_file": csv_path.name, "sha256": digest},
            {
                "method": "fetchHistoricalIndexData",
                "index": index_code,
                "from_date": start.isoformat(),
                "to_date": end.isoformat(),
                "period": "D",
            },
            fetched_at=fetched_at,
        )
    raw = pd.read_csv(csv_path, encoding="utf-8-sig")
    required = ("Date", "Open", "High", "Low", "Close")
    missing = [field for field in required if field not in raw.columns]
    if missing:
        raise ValueError(f"Observed BSE index CSV is missing fields: {missing}")
    parsed_dates = pd.to_datetime(raw["Date"], format="%d-%B-%Y", errors="raise").dt.date
    frame = pd.DataFrame(
        {
            "date": parsed_dates,
            "ticker": f"BSE:{index_code}",
            "open": pd.to_numeric(raw["Open"], errors="raise"),
            "high": pd.to_numeric(raw["High"], errors="raise"),
            "low": pd.to_numeric(raw["Low"], errors="raise"),
            "close": pd.to_numeric(raw["Close"], errors="raise"),
            "adj_close": pd.NA,
            "volume": pd.NA,
            "price_ticker": index_code,
            "price_exchange": "BSE",
            "source": "BSE",
            "fetched_at": fetched_at,
        }
    )
    frame = frame.loc[frame["date"].between(start, end)].reset_index(drop=True)
    _persist_prices(cfg, frame[PRICE_COLUMNS])
    run_price_checks(cfg)
    log.info(
        "Stored BSE historical index prices",
        extra={
            "ctx": {
                "index": index_code,
                "rows": len(frame),
                "start": start.isoformat(),
                "end": end.isoformat(),
                "raw_file": str(csv_path),
            }
        },
    )
    return frame[PRICE_COLUMNS]


def _read_bse_raw_json(path: Path) -> tuple[dict[str, Any], datetime]:
    envelope = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(envelope, dict) or not isinstance(envelope.get("response"), dict):
        raise ValueError(f"Invalid BSE raw index names envelope: {path}")
    fetched_value = envelope.get("fetched_at")
    if not isinstance(fetched_value, str):
        raise ValueError(f"BSE index names raw envelope is missing fetched_at: {path}")
    fetched_at = datetime.fromisoformat(fetched_value)
    if fetched_at.tzinfo is None or fetched_at.utcoffset() is None:
        raise ValueError("BSE index names fetched_at must be timezone-aware")
    return envelope["response"], fetched_at
