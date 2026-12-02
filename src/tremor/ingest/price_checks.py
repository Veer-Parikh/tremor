"""Flag, but never remove, daily-price quality issues.

Phase: 1 | Requirements: F3, N1, N4
In: daily prices, the benchmark-derived trading calendar, and observed corporate actions.
Out: ``data/interim/dq/price_flags.parquet``.
Rule: Preserve every price row; explain anomalies and cross-reference same-date actions.
"""

from __future__ import annotations

import json
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any, cast

import pandas as pd

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger

log = get_logger(__name__)
QUALITY_COLUMNS = [
    "ticker",
    "date",
    "flag",
    "details",
    "close_to_close_return",
    "corporate_action_related",
    "corporate_action_types",
]
EVENT_FLAG_COLUMNS = [
    "ticker",
    "date",
    "close_to_close_return",
    "flag_type",
    "has_action_nearby",
    "resolved",
]
DROPPED_PRICE_COLUMNS = ["ticker", "date", "volume", "close", "reason"]
MISSING_BAR_COLUMNS = [
    "ticker",
    "date",
    "provider",
    "provider_missing",
    "bhavcopy_available",
    "bhavcopy_close",
    "raw_file",
    "reason",
]
PRICE_VALUE_COLUMNS = ("open", "high", "low", "close", "adj_close")


def _as_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return cast(date, pd.Timestamp(value).date())


def _read_price_table(cfg: TremorConfig) -> pd.DataFrame:
    partitions = sorted(
        (Path(cfg.paths.data_interim) / "prices").glob("ticker=*/year=*/part.parquet")
    )
    if not partitions:
        return pd.DataFrame()
    return pd.concat([pd.read_parquet(path) for path in partitions], ignore_index=True)


def _read_action_tables(cfg: TremorConfig) -> pd.DataFrame:
    directory = Path(cfg.paths.data_interim) / "corporate_actions"
    tables = [
        pd.read_parquet(path)
        for path in (
            directory / "bse_actions.parquet",
            directory / "yfinance_actions.parquet",
        )
        if path.exists()
    ]
    return pd.concat(tables, ignore_index=True) if tables else pd.DataFrame()


def _read_action_announcements(cfg: TremorConfig) -> pd.DataFrame:
    columns = ["scrip_code", "category", "dissemination_time_ist"]
    evidence: list[dict[str, object]] = []
    raw_root = Path(cfg.paths.data_raw) / "bse_announcements"
    for path in sorted(raw_root.rglob("page_*.json")):
        envelope = json.loads(path.read_text(encoding="utf-8"))
        response = envelope.get("response") if isinstance(envelope, dict) else None
        rows = response.get("Table") if isinstance(response, dict) else None
        if not isinstance(rows, list):
            raise ValueError(f"BSE raw announcement page is missing its Table list: {path}")
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f"BSE raw announcement row is not an object: {path}")
            category = row.get("CATEGORYNAME")
            ticker = row.get("SCRIP_CD")
            published = row.get("DissemDT")
            if (
                str(category).casefold() not in {"corp. action", "corporate action"}
                or ticker is None
                or published is None
            ):
                continue
            evidence.append(
                {
                    "scrip_code": str(ticker),
                    "category": str(category),
                    "dissemination_time_ist": pd.Timestamp(published),
                }
            )
    return pd.DataFrame.from_records(evidence, columns=columns)


def _action_lookup(actions: pd.DataFrame) -> dict[tuple[str, date], set[str]]:
    if actions.empty or "ex_date" not in actions.columns:
        return {}
    ticker_columns = [column for column in ("ticker", "scrip_code") if column in actions.columns]
    if not ticker_columns:
        return {}
    lookup: dict[tuple[str, date], set[str]] = {}
    for row in actions.to_dict("records"):
        ex_date = row.get("ex_date")
        if ex_date is None or pd.isna(ex_date):
            continue
        kind = row.get("action_type")
        action_type = str(kind) if kind is not None and not pd.isna(kind) else "unspecified"
        for ticker_column in ticker_columns:
            ticker = row.get(ticker_column)
            if ticker is not None and not pd.isna(ticker):
                lookup.setdefault((str(ticker), _as_date(ex_date)), set()).add(action_type)
    return lookup


def _action_dates(actions: pd.DataFrame, announcements: pd.DataFrame) -> dict[str, set[date]]:
    dates: dict[str, set[date]] = {}
    if not actions.empty and "ex_date" in actions.columns:
        for row in actions.to_dict("records"):
            ex_date = row.get("ex_date")
            if ex_date is None or pd.isna(ex_date):
                continue
            for column in ("ticker", "scrip_code"):
                ticker = row.get(column)
                if ticker is not None and not pd.isna(ticker):
                    dates.setdefault(str(ticker), set()).add(_as_date(ex_date))

    announcement_fields = {"scrip_code", "category", "dissemination_time_ist"}
    if announcement_fields.issubset(announcements.columns):
        corp_actions = announcements.loc[
            announcements["category"]
            .astype(str)
            .str.casefold()
            .isin({"corp. action", "corporate action"})
        ]
        for row in corp_actions.to_dict("records"):
            ticker = row["scrip_code"]
            published = row["dissemination_time_ist"]
            if ticker is None or pd.isna(ticker) or published is None or pd.isna(published):
                continue
            dates.setdefault(str(ticker), set()).add(_as_date(published))
    return dates


def build_price_event_flags(
    cfg: TremorConfig,
    prices: pd.DataFrame,
    corporate_actions: pd.DataFrame | None = None,
    announcements: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Flag large close moves and identify corporate-action evidence within 14 days."""
    if prices.empty:
        return pd.DataFrame(columns=EVENT_FLAG_COLUMNS)
    required = {"ticker", "date", "close"}
    if not required.issubset(prices.columns):
        raise ValueError(f"Prices are missing event fields: {sorted(required - set(prices))}")

    frame = prices.loc[:, ["ticker", "date", "close"]].copy()
    frame["date"] = frame["date"].map(_as_date)
    frame["ticker"] = frame["ticker"].astype(str)
    frame = frame.loc[~frame["ticker"].str.startswith(("^", "BSE:"))]
    frame = frame.sort_values(["ticker", "date"], kind="stable")
    frame["close_to_close_return"] = (
        pd.to_numeric(frame["close"], errors="coerce")
        .groupby(frame["ticker"])
        .pct_change(fill_method=None)
    )
    extreme = frame["close_to_close_return"].abs().gt(cfg.prices.max_abs_close_return)
    action_dates = _action_dates(
        corporate_actions if corporate_actions is not None else pd.DataFrame(),
        announcements if announcements is not None else pd.DataFrame(),
    )
    rows: list[dict[str, object]] = []
    for row in frame.loc[extreme].itertuples(index=False):
        ticker = str(row.ticker)
        event_day = _as_date(row.date)
        has_action_nearby = any(
            abs((action_day - event_day).days) <= 14
            for action_day in action_dates.get(ticker, set())
        )
        rows.append(
            {
                "ticker": ticker,
                "date": event_day,
                "close_to_close_return": float(row.close_to_close_return),
                "flag_type": "action_related" if has_action_nearby else "suspect_unadjusted",
                "has_action_nearby": has_action_nearby,
                "resolved": False,
            }
        )
    result = pd.DataFrame.from_records(rows, columns=EVENT_FLAG_COLUMNS)
    if not result.empty:
        result = result.sort_values(["ticker", "date"], kind="stable").reset_index(drop=True)
    return result


def filter_off_calendar_zero_volume_prices(
    prices: pd.DataFrame, trading_calendar: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Remove only zero-volume stock rows outside the exchange calendar, with a DQ record."""
    if prices.empty:
        return prices.copy(), pd.DataFrame(columns=DROPPED_PRICE_COLUMNS)
    if "date" not in trading_calendar.columns or "date" not in prices.columns:
        raise ValueError("Prices and trading calendar must both contain date columns")
    if not {"ticker", "volume", "close"}.issubset(prices.columns):
        raise ValueError("Prices must contain ticker, volume and close to audit dropped rows")
    frame = prices.copy()
    frame["date"] = frame["date"].map(_as_date)
    calendar_days = {_as_date(value) for value in trading_calendar["date"].dropna()}
    zero_volume = pd.to_numeric(frame["volume"], errors="coerce").eq(0).fillna(False)
    is_stock = ~frame["ticker"].astype(str).str.startswith(("^", "BSE:"))
    drop_mask = zero_volume & is_stock & ~frame["date"].isin(calendar_days)
    dropped = frame.loc[drop_mask, ["ticker", "date", "volume", "close"]].copy()
    if not dropped.empty:
        dropped["reason"] = "zero volume on date outside official trading calendar"
    return (
        frame.loc[~drop_mask].reset_index(drop=True),
        dropped.reindex(columns=DROPPED_PRICE_COLUMNS).reset_index(drop=True),
    )


def prune_stored_off_calendar_zero_volume_prices(
    cfg: TremorConfig, trading_calendar: pd.DataFrame
) -> pd.DataFrame:
    """Apply the audited calendar rule to saved interim partitions (never to raw files)."""
    directory = Path(cfg.paths.data_interim) / "prices"
    dropped_frames: list[pd.DataFrame] = []
    for path in sorted(directory.glob("ticker=*/year=*/part.parquet")):
        saved = pd.read_parquet(path)
        retained, dropped = filter_off_calendar_zero_volume_prices(saved, trading_calendar)
        if dropped.empty:
            continue
        _atomic_parquet(retained, path)
        dropped_frames.append(dropped)
        for row in dropped.itertuples(index=False):
            log.warning(
                "Dropped off-calendar zero-volume stock price row",
                extra={
                    "ctx": {
                        "ticker": str(row.ticker),
                        "date": _as_date(row.date).isoformat(),
                        "reason": row.reason,
                    }
                },
            )
    return (
        pd.concat(dropped_frames, ignore_index=True)
        if dropped_frames
        else pd.DataFrame(columns=DROPPED_PRICE_COLUMNS)
    )


def record_price_bar_gap(
    cfg: TremorConfig,
    *,
    ticker: str,
    day: date,
    provider: str,
    bhavcopy_available: bool,
    bhavcopy_close: float | None,
    raw_file: str | None,
) -> Path:
    """Persist an explicit no-forward-fill record for a missing provider bar."""
    destination = Path(cfg.paths.data_interim) / "dq" / "missing_price_bars.parquet"
    row = pd.DataFrame(
        [
            {
                "ticker": str(ticker),
                "date": day,
                "provider": provider,
                "provider_missing": True,
                "bhavcopy_available": bhavcopy_available,
                "bhavcopy_close": bhavcopy_close,
                "raw_file": raw_file,
                "reason": (
                    "provider returned no bar; BSE bhavcopy confirms a traded bar"
                    if bhavcopy_available
                    else "provider returned no bar and BSE bhavcopy has no matching row"
                ),
            }
        ],
        columns=MISSING_BAR_COLUMNS,
    )
    if destination.exists():
        row = pd.concat([pd.read_parquet(destination), row], ignore_index=True)
    row = row.drop_duplicates(["ticker", "date", "provider"], keep="last")
    _atomic_parquet(row, destination)
    log.warning(
        "Recorded missing provider price bar",
        extra={
            "ctx": {
                "ticker": ticker,
                "date": day.isoformat(),
                "provider": provider,
                "bhavcopy_available": bhavcopy_available,
            }
        },
    )
    return destination


def _flag(
    ticker: str,
    day: date,
    flag_name: str,
    details: str,
    *,
    close_return: float | None = None,
    actions: set[str] | None = None,
) -> dict[str, Any]:
    action_types = sorted(actions or set())
    return {
        "ticker": ticker,
        "date": day,
        "flag": flag_name,
        "details": details,
        "close_to_close_return": close_return,
        "corporate_action_related": bool(action_types),
        "corporate_action_types": "|".join(action_types) if action_types else None,
    }


def _atomic_parquet(frame: pd.DataFrame, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".dq-", suffix=".parquet", dir=destination.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        frame.to_parquet(temporary_path, index=False)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def check_price_quality(
    cfg: TremorConfig,
    prices: pd.DataFrame,
    trading_calendar: pd.DataFrame,
    corporate_actions: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """Return one row per quality flag without changing the supplied prices."""
    if prices.empty:
        return pd.DataFrame(columns=QUALITY_COLUMNS)
    required = {"ticker", "date", *PRICE_VALUE_COLUMNS, "volume"}
    if not required.issubset(prices.columns):
        raise ValueError(
            f"Prices are missing required quality fields: {sorted(required - set(prices))}"
        )
    if "date" not in trading_calendar.columns:
        raise ValueError("Trading calendar must contain a date column")

    frame = prices.copy()
    frame["date"] = frame["date"].map(_as_date)
    frame["ticker"] = frame["ticker"].astype(str)
    calendar_days = {_as_date(value) for value in trading_calendar["date"].dropna()}
    actions = _action_lookup(corporate_actions if corporate_actions is not None else pd.DataFrame())
    flags: list[dict[str, Any]] = []

    duplicated = frame.duplicated(["ticker", "date"], keep=False)
    for row in frame.loc[duplicated, ["ticker", "date"]].drop_duplicates().itertuples(index=False):
        flags.append(_flag(row.ticker, row.date, "duplicate_date", "Multiple rows for ticker/date"))

    for column in PRICE_VALUE_COLUMNS:
        values = pd.to_numeric(frame[column], errors="coerce")
        for index in frame.index[values.le(0).fillna(False)]:
            row = frame.loc[index]
            flags.append(
                _flag(
                    str(row["ticker"]),
                    row["date"],
                    "non_positive_price",
                    f"{column}={row[column]}",
                )
            )

    high = pd.to_numeric(frame["high"], errors="coerce")
    low = pd.to_numeric(frame["low"], errors="coerce")
    for index in frame.index[(high < low).fillna(False)]:
        row = frame.loc[index]
        flags.append(
            _flag(
                str(row["ticker"]),
                row["date"],
                "high_below_low",
                f"high={row['high']} < low={row['low']}",
            )
        )

    volume = pd.to_numeric(frame["volume"], errors="coerce")
    is_index = frame["ticker"].str.startswith(("^", "BSE:"))
    zero_volume = volume.eq(0).fillna(False) & ~is_index
    for index in frame.index[zero_volume]:
        row = frame.loc[index]
        flags.append(_flag(str(row["ticker"]), row["date"], "zero_volume", "volume=0"))

    for ticker, group in frame.groupby("ticker", sort=False):
        available = set(group["date"])
        for day in sorted(calendar_days - available):
            flags.append(_flag(ticker, day, "missing_trading_day", "No price row on benchmark day"))

    ordered = frame.sort_values(["ticker", "date"], kind="stable").copy()
    ordered["close_to_close_return"] = (
        pd.to_numeric(ordered["close"], errors="coerce")
        .groupby(ordered["ticker"])
        .pct_change(fill_method=None)
    )
    threshold = cfg.prices.max_abs_close_return
    extreme = ordered["close_to_close_return"].abs().gt(threshold).fillna(False)
    for row in ordered.loc[extreme, ["ticker", "date", "close_to_close_return"]].itertuples(
        index=False
    ):
        action_types = actions.get((row.ticker, row.date), set())
        flags.append(
            _flag(
                row.ticker,
                row.date,
                "extreme_close_return",
                f"close-to-close return {row.close_to_close_return:.6f} exceeds {threshold:.6f}",
                close_return=float(row.close_to_close_return),
                actions=action_types,
            )
        )

    result = pd.DataFrame.from_records(flags, columns=QUALITY_COLUMNS)
    if not result.empty:
        result = result.sort_values(["ticker", "date", "flag"], kind="stable").reset_index(
            drop=True
        )
    return result


def run_price_checks(
    cfg: TremorConfig,
    prices: pd.DataFrame | None = None,
    trading_calendar: pd.DataFrame | None = None,
    corporate_actions: pd.DataFrame | None = None,
    observed_prices: pd.DataFrame | None = None,
    dropped_price_rows: pd.DataFrame | None = None,
    calendar_start: date | None = None,
    calendar_end: date | None = None,
) -> pd.DataFrame:
    """Load saved artifacts when not supplied, write flags, and return the quality report."""
    price_frame = prices if prices is not None else _read_price_table(cfg)
    calendar_path = Path(cfg.paths.data_interim) / "calendar" / "trading_days.parquet"
    calendar = (
        trading_calendar
        if trading_calendar is not None
        else pd.read_parquet(calendar_path)
        if calendar_path.exists()
        else pd.DataFrame(columns=["date"])
    )
    if calendar_start is not None or calendar_end is not None:
        bounds = [bound for bound in (calendar_start, calendar_end) if bound is not None]
        if not price_frame.empty:
            price_dates = price_frame["date"].map(_as_date)
            bounds.extend([price_dates.min(), price_dates.max()])
        if bounds:
            first_day, last_day = min(bounds), max(bounds)
            calendar_days = calendar["date"].map(_as_date)
            calendar = calendar.loc[calendar_days.between(first_day, last_day)].reset_index(
                drop=True
            )
    action_frame = corporate_actions if corporate_actions is not None else _read_action_tables(cfg)
    report = check_price_quality(cfg, price_frame, calendar, action_frame)
    destination = Path(cfg.paths.data_interim) / "dq" / "price_flags.parquet"
    if observed_prices is not None and not observed_prices.empty:
        observed_flags = check_price_quality(cfg, observed_prices, calendar, action_frame)
        duplicates = observed_flags.loc[observed_flags["flag"] == "duplicate_date"]
        report = pd.concat([report, duplicates], ignore_index=True)
    elif destination.exists():
        previous = pd.read_parquet(destination)
        duplicates = previous.loc[previous["flag"] == "duplicate_date"]
        report = pd.concat([report, duplicates], ignore_index=True)
    if not report.empty:
        report = report.drop_duplicates(
            ["ticker", "date", "flag", "details"], keep="first"
        ).sort_values(["ticker", "date", "flag"], kind="stable")
    _atomic_parquet(report, destination)

    announcement_parts = sorted(
        (Path(cfg.paths.data_interim) / "announcements").glob("month=*/part.parquet")
    )
    announcement_frames: list[pd.DataFrame] = []
    for path in announcement_parts:
        announcement_frame = pd.read_parquet(path)
        if {"scrip_code", "category", "dissemination_time_ist"}.issubset(
            announcement_frame.columns
        ):
            announcement_frames.append(
                announcement_frame.loc[:, ["scrip_code", "category", "dissemination_time_ist"]]
            )
    announcements = pd.concat(
        [*announcement_frames, _read_action_announcements(cfg)],
        ignore_index=True,
    )
    event_flags = build_price_event_flags(cfg, price_frame, action_frame, announcements)
    event_path = Path(cfg.paths.data_interim) / "dq" / "price_event_flags.parquet"
    if event_path.exists() and not event_flags.empty:
        previous_events = pd.read_parquet(event_path)
        if {"ticker", "date", "flag_type", "resolved"}.issubset(previous_events.columns):
            previous_events["date"] = previous_events["date"].map(_as_date)
            resolved = previous_events.set_index(["ticker", "date", "flag_type"])["resolved"]
            for index, row in event_flags.iterrows():
                key = (row["ticker"], row["date"], row["flag_type"])
                if key in resolved.index:
                    event_flags.at[index, "resolved"] = bool(resolved.loc[key])
    _atomic_parquet(event_flags, event_path)

    dropped_path = Path(cfg.paths.data_interim) / "dq" / "dropped_price_rows.parquet"
    new_drops = (
        dropped_price_rows.reindex(columns=DROPPED_PRICE_COLUMNS)
        if dropped_price_rows is not None
        else pd.DataFrame(columns=DROPPED_PRICE_COLUMNS)
    )
    if dropped_path.exists():
        new_drops = pd.concat([pd.read_parquet(dropped_path), new_drops], ignore_index=True)
    if not new_drops.empty:
        new_drops = new_drops.drop_duplicates(
            ["ticker", "date", "reason"], keep="first"
        ).sort_values(["ticker", "date"], kind="stable")
    _atomic_parquet(new_drops, dropped_path)

    counts = report["flag"].value_counts().to_dict() if not report.empty else {}
    log.info(
        "Saved price quality flags",
        extra={
            "ctx": {
                "rows_checked": len(price_frame),
                "flags": counts,
                "path": str(destination),
                "event_flags": len(event_flags),
                "dropped_price_rows": len(new_drops),
            }
        },
    )
    return report
