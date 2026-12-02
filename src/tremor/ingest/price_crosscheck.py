"""Compare the active and secondary daily price providers (Phase 1, F3).

In: A saved ticker map, a deterministic sample size, and a recent date window.
Out: Markdown summary and CSV date-level percentage differences under reports/.
Rule: Do not substitute unavailable sources; credential and API failures remain explicit.
"""

from __future__ import annotations

import random
import tempfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.ingest.providers import create_price_provider
from tremor.ingest.providers.base import PriceProvider
from tremor.ingest.providers.bse_bhavcopy_provider import BSEBhavcopyProvider
from tremor.ingest.providers.indianapi_provider import IndianAPIProvider

log = get_logger(__name__)
DETAIL_COLUMNS = [
    "ticker",
    "date",
    "active_provider",
    "secondary_provider",
    "active_close",
    "secondary_close",
    "percent_difference",
    "absolute_percent_difference",
]


@dataclass(frozen=True)
class CrosscheckArtifacts:
    """Paths and outcome for one provider cross-check run."""

    summary_path: Path
    details_path: Path
    status: str


def _atomic_text(destination: Path, text: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        prefix=".crosscheck-",
        suffix=".tmp",
        dir=destination.parent,
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)
        temporary.write(text)
        temporary.flush()
    try:
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def _report_paths(cfg: TremorConfig) -> tuple[Path, Path, datetime]:
    now = datetime.now(ZoneInfo(cfg.market.timezone))
    stamp = now.strftime("%Y%m%dT%H%M%S%z")
    root = Path(cfg.paths.reports)
    return (
        root / f"prices_crosscheck_{stamp}.md",
        root / f"prices_crosscheck_{stamp}_details.csv",
        now,
    )


def _write_report(
    cfg: TremorConfig,
    summary_path: Path,
    details_path: Path,
    *,
    status: str,
    sample: int,
    days: int,
    start: date,
    end: date,
    details: pd.DataFrame,
    secondary_name: str,
    window_kind: str,
    note: str | None = None,
) -> CrosscheckArtifacts:
    tolerance = cfg.prices.crosscheck_tolerance_percent
    absolute = (
        details["absolute_percent_difference"] if not details.empty else pd.Series(dtype=float)
    )
    median = float(absolute.median()) if not absolute.empty else None
    percentile_95 = float(absolute.quantile(0.95)) if not absolute.empty else None
    over = (
        sorted(
            details.loc[details["absolute_percent_difference"] > tolerance, "ticker"]
            .astype(str)
            .unique()
        )
        if not details.empty
        else []
    )
    details_path.parent.mkdir(parents=True, exist_ok=True)
    details.to_csv(details_path, index=False)
    summary_lines = [
        "# Price-provider cross-check",
        "",
        f"- **Status:** {status}",
        f"- **Active provider:** `{cfg.data.price_source}`",
        f"- **Secondary provider:** `{secondary_name}`",
        f"- **Requested sample / window:** {sample} / {days} {window_kind}",
        f"- **Date window:** {start.isoformat()} through {end.isoformat()} (inclusive)",
        f"- **Close comparisons:** {len(details)}",
        f"- **Median absolute difference:** {median:.6f}%"
        if median is not None
        else "- **Median absolute difference:** N/A",
        f"- **95th percentile absolute difference:** {percentile_95:.6f}%"
        if percentile_95 is not None
        else "- **95th percentile absolute difference:** N/A",
        f"- **Configured tolerance:** {tolerance:.6f}%",
        f"- **Tickers with any date over tolerance:** {', '.join(over) if over else 'None'}",
        f"- **Date-level details:** `{details_path.as_posix()}`",
    ]
    if note:
        summary_lines.extend(["", f"> {note}"])
    _atomic_text(summary_path, "\n".join(summary_lines) + "\n")
    log.info(
        "Wrote provider cross-check report",
        extra={
            "ctx": {
                "status": status,
                "comparisons": len(details),
                "summary": str(summary_path),
                "details": str(details_path),
                "tickers_over_tolerance": over,
            }
        },
    )
    return CrosscheckArtifacts(summary_path, details_path, status)


def _provider_ticker(row: pd.Series, source: str, cfg: TremorConfig) -> str:
    if source == "bse_bhavcopy":
        scrip_code = row.get("scrip_code")
        if scrip_code is not None and not pd.isna(scrip_code):
            return str(scrip_code)
        raise ValueError("No BSE scrip code is available for bhavcopy matching")
    if source == "indianapi":
        symbol = row.get("nse_symbol")
        company_name = row.get("company_name_bse")
        if isinstance(symbol, str) and symbol:
            return symbol
        if isinstance(company_name, str) and company_name:
            return company_name
        raise ValueError(f"No documented IndianAPI lookup name for {row.get('scrip_code')}")
    ticker = row.get("price_ticker")
    if isinstance(ticker, str) and ticker.endswith((cfg.prices.nse_suffix, cfg.prices.bse_suffix)):
        return ticker
    symbol = row.get("nse_symbol")
    if isinstance(symbol, str) and symbol:
        return f"{symbol}{cfg.prices.nse_suffix}"
    if isinstance(ticker, str) and ticker:
        return ticker
    raise ValueError(f"No Yahoo ticker is available for {row.get('scrip_code')}")


def _close_series(frame: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    required = {"date", "close"}
    if not required.issubset(frame.columns):
        raise ValueError(
            f"Provider returned no standard close series: {sorted(required - set(frame))}"
        )
    result = frame.loc[:, ["date", "close"]].copy()
    result["date"] = result["date"].map(
        lambda value: value.date() if isinstance(value, datetime) else value
    )
    result["close"] = pd.to_numeric(result["close"], errors="coerce")
    return result.loc[result["date"].between(start, end)].dropna(subset=["close"])


def _compare(
    cfg: TremorConfig,
    companies: pd.DataFrame,
    active_provider: PriceProvider,
    secondary_provider: PriceProvider,
    active_name: str,
    secondary_name: str,
    start: date,
    end: date,
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    for company in companies.to_dict("records"):
        row = pd.Series(company)
        active_ticker = _provider_ticker(row, active_name, cfg)
        secondary_ticker = _provider_ticker(row, secondary_name, cfg)
        active = _close_series(
            active_provider.get_daily_prices(active_ticker, start, end), start, end
        ).rename(columns={"close": "active_close"})
        secondary = _close_series(
            secondary_provider.get_daily_prices(secondary_ticker, start, end), start, end
        ).rename(columns={"close": "secondary_close"})
        aligned = active.merge(secondary, on="date", how="inner")
        aligned = aligned.loc[aligned["secondary_close"].ne(0)]
        for record in aligned.to_dict("records"):
            active_close = float(record["active_close"])
            secondary_close = float(record["secondary_close"])
            difference = (active_close - secondary_close) / abs(secondary_close) * 100
            rows.append(
                {
                    "ticker": str(row["scrip_code"]),
                    "date": record["date"],
                    "active_provider": active_name,
                    "secondary_provider": secondary_name,
                    "active_close": active_close,
                    "secondary_close": secondary_close,
                    "percent_difference": difference,
                    "absolute_percent_difference": abs(difference),
                }
            )
    return pd.DataFrame.from_records(rows, columns=DETAIL_COLUMNS)


def run_price_crosscheck(
    cfg: TremorConfig,
    *,
    sample: int = 30,
    days: int = 30,
    secondary: str | None = None,
) -> CrosscheckArtifacts:
    """Compare recent close series and persist a summary plus date-level detail."""
    if sample < 1:
        raise ValueError("sample must be at least 1")
    if days < 1:
        raise ValueError("days must be at least 1")
    summary_path, details_path, now = _report_paths(cfg)
    last_complete_day = now.date() - timedelta(days=1)
    active_name = cfg.data.price_source
    secondary_name = secondary or ("indianapi" if active_name == "yfinance" else "yfinance")
    if secondary_name not in {"yfinance", "indianapi", "bse_bhavcopy"}:
        raise ValueError(f"Unsupported secondary provider {secondary_name!r}")
    if secondary_name == active_name:
        raise ValueError("The secondary provider must differ from the active provider")
    window_kind = "trading sessions" if secondary_name == "bse_bhavcopy" else "calendar days"
    if secondary_name == "bse_bhavcopy":
        calendar_path = Path(cfg.paths.data_interim) / "calendar" / "trading_days.parquet"
        if not calendar_path.exists():
            raise FileNotFoundError(
                "Build the trading calendar before running bhavcopy cross-check"
            )
        calendar = pd.read_parquet(calendar_path, columns=["date"])
        eligible_days = sorted(
            day
            for value in calendar["date"].dropna()
            if (day := pd.Timestamp(value).date()) <= last_complete_day
        )
        if not eligible_days:
            raise ValueError("No complete trading sessions are available for the cross-check")
        window_days = eligible_days[-days:]
        start, end = window_days[0], window_days[-1]
        days = len(window_days)
    else:
        end = last_complete_day
        start = end - timedelta(days=days - 1)
    details = pd.DataFrame(columns=DETAIL_COLUMNS)

    indianapi = IndianAPIProvider(cfg)
    if "indianapi" in {active_name, secondary_name} and not indianapi.is_configured:
        return _write_report(
            cfg,
            summary_path,
            details_path,
            status="BLOCKED",
            sample=sample,
            days=days,
            start=start,
            end=end,
            details=details,
            secondary_name=secondary_name,
            window_kind=window_kind,
            note="INDIANAPI_KEY is missing from .env and the process environment; no API request "
            "was made and no percentage differences were fabricated.",
        )
    if active_name not in {"yfinance", "indianapi"}:
        raise ValueError(f"Cross-check is not implemented for active provider {active_name!r}")
    if secondary_name == "bse_bhavcopy" and active_name != "yfinance":
        raise ValueError(
            "BSE bhavcopy cross-check currently requires yfinance as the active source"
        )

    map_path = Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet"
    if not map_path.exists():
        raise FileNotFoundError("Build the ticker map before running a provider cross-check")
    mapping = pd.read_parquet(map_path)
    eligible = mapping.loc[mapping["status"] == "ok"].copy()
    if eligible.empty:
        raise ValueError("No price-mapped companies are available for the cross-check")
    count = min(sample, len(eligible))
    rng = random.Random(cfg.project.seed)
    selected = eligible.iloc[sorted(rng.sample(range(len(eligible)), count))].reset_index(drop=True)

    active_provider = create_price_provider(cfg, active_name)
    secondary_provider = (
        BSEBhavcopyProvider(cfg)
        if secondary_name == "bse_bhavcopy"
        else create_price_provider(cfg, secondary_name)
    )
    details = _compare(
        cfg,
        selected,
        active_provider,
        secondary_provider,
        active_name,
        secondary_name,
        start,
        end,
    )
    status = "COMPLETE" if not details.empty else "NO_OVERLAPPING_DATES"
    return _write_report(
        cfg,
        summary_path,
        details_path,
        status=status,
        sample=count,
        days=days,
        start=start,
        end=end,
        details=details,
        secondary_name=secondary_name,
        window_kind=window_kind,
    )
