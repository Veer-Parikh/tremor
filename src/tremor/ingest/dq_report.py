"""Read-only data quality summaries for saved Tremor artifacts.

Phase: 1 | Requirements: F3, F4, N3, N7
In: Configured interim/processed tables, state files, and generated reports.
Out: Human-readable table coverage, duplicate, mapping, watermark, and event-flag summaries.
Rule: Inspect saved artifacts only; never fetch data or modify tables.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from tremor.common.io import read_state
from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.ingest.fundamentals import fundamentals_coverage

log = get_logger(__name__)

_DATE_COLUMNS = (
    "date",
    "dissemination_time_ist",
    "news_time_ist",
    "snapshot_date",
    "ex_date",
)


@dataclass(frozen=True)
class _Table:
    name: str
    frame: pd.DataFrame


def _table_name(zone: str, root: Path, path: Path) -> str:
    relative = path.relative_to(root)
    if len(relative.parts) > 1 and relative.parts[1].endswith(".parquet"):
        logical = f"{relative.parts[0]}/{Path(relative.parts[1]).stem}"
    elif len(relative.parts) > 1:
        logical = relative.parts[0]
    else:
        logical = Path(relative.parts[0]).stem
    return f"{zone}/{logical}"


def _load_tables(cfg: TremorConfig) -> list[_Table]:
    tables: dict[str, list[pd.DataFrame]] = {}
    for zone, root in (
        ("interim", Path(cfg.paths.data_interim)),
        ("processed", Path(cfg.paths.data_processed)),
    ):
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.parquet")):
            name = _table_name(zone, root, path)
            tables.setdefault(name, []).append(pd.read_parquet(path))
    return [
        _Table(name, pd.concat(frames, ignore_index=True, sort=False))
        for name, frames in sorted(tables.items())
    ]


def _date_coverage(frame: pd.DataFrame) -> str:
    for column in _DATE_COLUMNS:
        if column in frame.columns:
            values = pd.to_datetime(frame[column], errors="coerce", utc=True).dropna()
            if not values.empty:
                return f"{values.min().date()} .. {values.max().date()}"
    return "n/a"


def _duplicate_key(name: str, frame: pd.DataFrame) -> list[str] | None:
    if "announcements" in name:
        candidates = ["ann_id"]
    elif name.endswith("/securities"):
        candidates = ["scrip_code", "snapshot_date"]
    elif name.endswith("/ticker_map"):
        candidates = ["scrip_code"]
    elif name.endswith("/prices"):
        candidates = ["ticker", "date"]
    elif name.endswith("/trading_days"):
        candidates = ["date"]
    elif name.endswith("/bse_actions"):
        candidates = ["scrip_code", "ex_date", "purpose"]
    elif name.endswith("/price_event_flags"):
        candidates = ["ticker", "date", "flag_type"]
    else:
        return None
    return candidates if set(candidates).issubset(frame.columns) else None


def _format_table_summary(tables: list[_Table]) -> list[str]:
    lines = ["Tables (rows; date coverage):"]
    if not tables:
        return [*lines, "- No interim or processed Parquet tables found."]
    for table in tables:
        lines.append(f"- `{table.name}`: {len(table.frame)} rows; {_date_coverage(table.frame)}")

    lines.extend(["", "Duplicate checks:"])
    checked = False
    for table in tables:
        key = _duplicate_key(table.name, table.frame)
        if key is None:
            continue
        checked = True
        duplicate_count = int(table.frame.duplicated(key, keep=False).sum())
        lines.append(
            f"- `{table.name}` by {', '.join(f'`{column}`' for column in key)}: "
            f"{duplicate_count} duplicate rows"
        )
    if not checked:
        lines.append("- No recognized unique-key tables found.")
    return lines


def _announcement_mapping_summary(cfg: TremorConfig) -> list[str]:
    announcement_paths = sorted(
        (Path(cfg.paths.data_interim) / "announcements").glob("month=*/part.parquet")
    )
    if announcement_paths:
        announcements = pd.concat(
            [pd.read_parquet(path, columns=["scrip_code"]) for path in announcement_paths],
            ignore_index=True,
        )
        announcements = announcements.loc[announcements["scrip_code"].notna()].copy()
        announcements["scrip_code"] = announcements["scrip_code"].astype(str)
    else:
        announcements = pd.DataFrame(columns=["scrip_code"])

    map_path = Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet"
    if not map_path.exists():
        return [
            f"Announcements without matching price ticker: {len(announcements)} rows "
            f"({announcements['scrip_code'].nunique()} scrip codes); ticker map is missing.",
            "- Top reasons: ticker map has not been built.",
        ]
    mapping = pd.read_parquet(map_path)
    required = {"scrip_code", "price_ticker", "mapping_method"}
    if not required.issubset(mapping.columns):
        raise ValueError(
            f"Ticker map is missing required columns: {sorted(required - set(mapping))}"
        )
    mapping["scrip_code"] = mapping["scrip_code"].astype(str)
    valid_codes = set(
        mapping.loc[
            mapping["price_ticker"].notna() & mapping["price_ticker"].astype(str).ne(""),
            "scrip_code",
        ]
    )
    missing_rows = announcements.loc[~announcements["scrip_code"].isin(valid_codes)]
    reasons_by_code: dict[str, str] = {}
    if "no_price_source_reason" in mapping.columns:
        reasons_by_code = (
            mapping.loc[:, ["scrip_code", "no_price_source_reason"]]
            .drop_duplicates("scrip_code", keep="last")
            .set_index("scrip_code")["no_price_source_reason"]
            .fillna("mapping has no usable price ticker")
            .astype(str)
            .to_dict()
        )
    reason_counts = Counter(
        reasons_by_code.get(code, "scrip code is absent from ticker map")
        for code in missing_rows["scrip_code"].astype(str)
    )
    lines = [
        f"Announcements without matching price ticker: {len(missing_rows)} rows "
        f"({missing_rows['scrip_code'].nunique()} scrip codes).",
        "Top reasons:",
    ]
    lines.extend(
        f"- {reason}: {count} announcement rows" for reason, count in reason_counts.most_common(5)
    )
    if not reason_counts:
        lines.append("- None")
    return lines


def _mapping_summary(cfg: TremorConfig) -> list[str]:
    map_path = Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet"
    if not map_path.exists():
        return ["Companies with mapping_method=none: unavailable (ticker map is missing)."]
    mapping = pd.read_parquet(map_path)
    none = mapping.loc[mapping["mapping_method"].astype(str).eq("none")]
    percent = (len(none) / len(mapping) * 100) if not mapping.empty else 0.0
    lines = [
        f"Companies with mapping_method=none: {len(none)} / {len(mapping)} ({percent:.2f}%).",
        "Top no-source reasons:",
    ]
    reason_column = "no_price_source_reason"
    if reason_column in none.columns and not none.empty:
        lines.extend(
            f"- {reason}: {count} companies"
            for reason, count in none[reason_column]
            .fillna("reason not recorded")
            .astype(str)
            .value_counts()
            .head(5)
            .items()
        )
    else:
        lines.append("- None")
    return lines


def _watermarks(cfg: TremorConfig, tables: list[_Table]) -> list[str]:
    lines = ["Latest source watermarks:"]
    state = read_state(Path(cfg.paths.announcement_state))
    lines.append(f"- BSE announcements: {state.get('last_completed_day', 'not set')}")

    by_name = {table.name: table.frame for table in tables}
    master = by_name.get("interim/master/securities")
    master_value = "not set"
    if master is not None and "snapshot_date" in master:
        values = pd.to_datetime(master["snapshot_date"], errors="coerce").dropna()
        if not values.empty:
            master_value = str(values.max().date())
    lines.append(f"- BSE security master: {master_value}")

    nse_metadata: list[tuple[str, str]] = []
    raw_master = Path(cfg.paths.data_raw) / "master"
    if raw_master.exists():
        for path in raw_master.glob("*.json"):
            metadata = json.loads(path.read_text(encoding="utf-8"))
            fetched_at = metadata.get("fetched_at") if isinstance(metadata, dict) else None
            if isinstance(fetched_at, str):
                nse_metadata.append((fetched_at, path.name))
    nse_value = max(nse_metadata)[0] if nse_metadata else "not set"
    lines.append(f"- NSE equity master: {nse_value}")

    prices = by_name.get("interim/prices")
    if prices is not None and {"source", "date"}.issubset(prices.columns):
        dates = pd.to_datetime(prices["date"], errors="coerce").dt.date
        source_dates = prices.assign(_date=dates).groupby("source")["_date"].max()
        for source, latest in sorted(source_dates.items()):
            lines.append(f"- {source} prices: {latest}")
    else:
        lines.append("- Prices: not set")

    for table_name, label in (
        ("interim/corporate_actions/bse_actions", "BSE corporate actions"),
        ("interim/corporate_actions/yfinance_actions", "Yahoo corporate actions"),
    ):
        action_table = by_name.get(table_name)
        column = "ex_date"
        if action_table is not None and column in action_table:
            values = pd.to_datetime(action_table[column], errors="coerce").dropna()
            if not values.empty:
                lines.append(f"- {label}: {values.max().date()}")
    return lines


def _calendar_summary(cfg: TremorConfig) -> list[str]:
    path = Path(cfg.paths.data_interim) / "calendar" / "trading_days.parquet"
    if not path.exists():
        return ["Trading calendar: not built."]
    calendar = pd.read_parquet(path, columns=["date"])
    dates = pd.to_datetime(calendar["date"], errors="coerce").dropna()
    latest = str(dates.max().date()) if not dates.empty else "n/a"
    return [f"Trading calendar: {len(dates)} dates; latest {latest}."]


def _event_flags_summary(cfg: TremorConfig) -> list[str]:
    path = Path(cfg.paths.data_interim) / "dq" / "price_event_flags.parquet"
    if not path.exists():
        return ["Unresolved suspect_unadjusted flags: 0 (flags table not built)."]
    flags = pd.read_parquet(path)
    unresolved = flags["flag_type"].eq("suspect_unadjusted") & ~flags["resolved"].astype(bool)
    return [f"Unresolved suspect_unadjusted flags: {int(unresolved.sum())}."]


def _latest_crosscheck(cfg: TremorConfig) -> list[str]:
    paths = sorted(
        Path(cfg.paths.reports).glob("prices_crosscheck_*.md"),
        key=lambda path: path.stat().st_mtime,
    )
    text = next(
        (
            candidate.read_text(encoding="utf-8")
            for candidate in reversed(paths)
            if "- **Secondary provider:** `bse_bhavcopy`" in candidate.read_text(encoding="utf-8")
        ),
        None,
    )
    if text is None:
        return ["Latest BSE bhavcopy cross-check: no report found."]
    lines = [line for line in text.splitlines() if line.startswith("- **")]
    return ["Latest BSE bhavcopy cross-check:", *(f"  {line}" for line in lines)]


def render_dq_report(cfg: TremorConfig, *, company_scope: pd.DataFrame | None = None) -> str:
    """Build a human-readable report from saved data, with no network or writes."""
    tables = _load_tables(cfg)
    sections = [
        "# Tremor data quality report",
        "",
        *_format_table_summary(tables),
        "",
        *_calendar_summary(cfg),
        "",
        *_event_flags_summary(cfg),
        "",
        *_mapping_summary(cfg),
        "",
        *_announcement_mapping_summary(cfg),
        "",
        *fundamentals_coverage(cfg, company_scope),
        "",
        *_watermarks(cfg, tables),
        "",
        *_latest_crosscheck(cfg),
    ]
    report = "\n".join(sections)
    log.info(
        "Rendered read-only data quality report",
        extra={"ctx": {"tables": len(tables), "characters": len(report)}},
    )
    return report


def render_price_event_flags(cfg: TremorConfig) -> str:
    """Format saved price-event flags and their resolved status."""
    path = Path(cfg.paths.data_interim) / "dq" / "price_event_flags.parquet"
    if not path.exists():
        return "No price_event_flags table found."
    flags = pd.read_parquet(path)
    if flags.empty:
        return "No price event flags."
    flags = flags.sort_values(["ticker", "date", "flag_type"], kind="stable")
    lines = [
        "ticker | date | close_to_close_return | flag_type | action_nearby | status",
        "--- | --- | ---: | --- | --- | ---",
    ]
    for row in flags.itertuples(index=False):
        status = "resolved" if bool(row.resolved) else "unresolved"
        return_percent = float(row.close_to_close_return) * 100
        lines.append(
            f"{row.ticker} | {row.date} | {return_percent:.2f}% | {row.flag_type} | "
            f"{bool(row.has_action_nearby)} | {status}"
        )
    return "\n".join(lines)
