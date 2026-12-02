"""Build configured in-universe announcement views and group coverage statistics.

Phase: 1 | Requirements: F1, F3, F4
In: complete normalized announcements, BSE master snapshots, and the NSE ticker map.
Out: a separately filtered in-universe announcement table and group-level coverage metrics.
Rule: Never filter or rewrite raw or complete normalized announcement data.
"""

from __future__ import annotations

import tempfile
from datetime import date
from pathlib import Path

import pandas as pd

from tremor.core.config import TremorConfig


def _read_announcements(cfg: TremorConfig) -> pd.DataFrame:
    """Read every normalized announcement month without changing source partitions."""
    paths = sorted((Path(cfg.paths.data_interim) / "announcements").glob("month=*/part.parquet"))
    if not paths:
        raise FileNotFoundError("No normalized announcement partitions were found")
    return pd.concat([pd.read_parquet(path) for path in paths], ignore_index=True)


def _read_latest_master(cfg: TremorConfig) -> pd.DataFrame:
    """Read the latest dated BSE security master snapshot."""
    path = Path(cfg.paths.data_interim) / "master" / "securities.parquet"
    if not path.exists():
        raise FileNotFoundError(f"BSE master table does not exist: {path}")
    master = pd.read_parquet(path)
    if master.empty:
        return master
    dates = pd.to_datetime(master["snapshot_date"]).dt.date
    latest = master.loc[dates == dates.max()]
    if "status" in latest.columns:
        latest = latest.loc[latest["status"].astype(str).str.casefold().eq("active")]
    return latest.drop_duplicates("scrip_code", keep="last").copy()


def _read_ticker_map(cfg: TremorConfig) -> pd.DataFrame:
    """Read the saved exchange mapping; listing status is never inferred from prices."""
    path = Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet"
    if not path.exists():
        raise FileNotFoundError(f"Ticker map does not exist: {path}; run `master map` first")
    return pd.read_parquet(path)


def _atomic_parquet(frame: pd.DataFrame, destination: Path) -> None:
    """Atomically replace a derived interim Parquet view."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".universe-", suffix=".parquet", dir=destination.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        frame.to_parquet(temporary_path, index=False)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def build_in_universe_announcements(
    cfg: TremorConfig,
    announcements: pd.DataFrame | None = None,
    master: pd.DataFrame | None = None,
    ticker_map: pd.DataFrame | None = None,
    *,
    start: date | None = None,
    end: date | None = None,
    persist: bool = True,
) -> pd.DataFrame:
    """Filter announcements by configured BSE groups and optional NSE-listing requirement."""
    frame = announcements if announcements is not None else _read_announcements(cfg)
    master_frame = master if master is not None else _read_latest_master(cfg)
    required = {"ann_id", "scrip_code", "dissemination_time_ist"}
    if not required.issubset(frame.columns):
        raise ValueError(
            f"Announcements are missing fields: {sorted(required - set(frame.columns))}"
        )
    if not {"scrip_code", "group"}.issubset(master_frame.columns):
        raise ValueError("BSE master must contain scrip_code and group")

    frame = frame.copy()
    frame["scrip_code"] = frame["scrip_code"].astype(str)
    dissemination = pd.to_datetime(frame["dissemination_time_ist"], errors="raise")
    day_values = dissemination.dt.date
    if start is not None:
        frame = frame.loc[day_values >= start].copy()
        day_values = day_values.loc[frame.index]
    if end is not None:
        frame = frame.loc[day_values <= end].copy()
    frame["scrip_code"] = frame["scrip_code"].astype(str)

    master_rows = master_frame.copy()
    if "status" in master_rows.columns:
        master_rows = master_rows.loc[
            master_rows["status"].astype(str).str.casefold().eq("active")
        ].copy()
    master_rows = master_rows[["scrip_code", "group"]]
    master_rows["scrip_code"] = master_rows["scrip_code"].astype(str)
    master_rows["group"] = master_rows["group"].astype(str).str.upper()
    master_rows = master_rows.drop_duplicates("scrip_code", keep="last")
    result = frame.merge(master_rows, on="scrip_code", how="inner", validate="many_to_one")
    selected_groups = {group.upper() for group in cfg.universe.groups}
    excluded_groups = {group.upper() for group in cfg.universe.exclude_groups}
    result = result.loc[result["group"].isin(selected_groups)].copy()
    result = result.loc[~result["group"].isin(excluded_groups)].copy()

    if cfg.universe.require_nse_listing:
        mapping = ticker_map if ticker_map is not None else _read_ticker_map(cfg)
        if not {"scrip_code", "nse_symbol"}.issubset(mapping.columns):
            raise ValueError("Ticker map must contain scrip_code and nse_symbol")
        nse_listed = set(
            mapping.loc[
                mapping["nse_symbol"].notna()
                & mapping["nse_symbol"].astype(str).str.strip().ne(""),
                "scrip_code",
            ].astype(str)
        )
        result = result.loc[result["scrip_code"].isin(nse_listed)].copy()

    result = result.sort_values(["dissemination_time_ist", "ann_id"], kind="stable")
    destination = Path(cfg.paths.data_interim) / "announcements" / "in_universe.parquet"
    result = result.reset_index(drop=True)
    if persist:
        _atomic_parquet(result, destination)
    return result


def group_announcement_stats(
    announcements: pd.DataFrame,
    master: pd.DataFrame,
    ticker_map: pd.DataFrame,
    groups: list[str] | tuple[str, ...] | None = None,
) -> tuple[pd.DataFrame, list[str]]:
    """Return announcement counts, shares, ISIN match shares, and unknown scrip codes."""
    if not {"scrip_code", "group"}.issubset(master.columns):
        raise ValueError("BSE master must contain scrip_code and group")
    if not {"scrip_code", "mapping_method"}.issubset(ticker_map.columns):
        raise ValueError("Ticker map must contain scrip_code and mapping_method")
    if not {"scrip_code"}.issubset(announcements.columns):
        raise ValueError("Announcements must contain scrip_code")

    master_rows = master[["scrip_code", "group"]].copy()
    if "status" in master.columns:
        active_codes = set(
            master.loc[
                master["status"].astype(str).str.casefold().eq("active"), "scrip_code"
            ].astype(str)
        )
        master_rows = master_rows.loc[master_rows["scrip_code"].astype(str).isin(active_codes)]
    master_rows["scrip_code"] = master_rows["scrip_code"].astype(str)
    master_rows["group"] = master_rows["group"].astype(str).str.upper()
    master_rows = master_rows.drop_duplicates("scrip_code", keep="last")
    mapping = ticker_map[["scrip_code", "mapping_method"]].copy()
    mapping["scrip_code"] = mapping["scrip_code"].astype(str)
    mapping = mapping.drop_duplicates("scrip_code", keep="last")

    rows = announcements[["scrip_code"]].copy()
    rows["scrip_code"] = rows["scrip_code"].astype(str)
    known_codes = set(master_rows["scrip_code"])
    unknown_codes = sorted(set(rows["scrip_code"]) - known_codes)
    joined = rows.merge(master_rows, on="scrip_code", how="inner", validate="many_to_one")
    joined = joined.merge(mapping, on="scrip_code", how="left", validate="many_to_one")
    total_rows = len(announcements)
    records: list[dict[str, object]] = []
    group_names = sorted(
        {str(group).upper() for group in groups}
        if groups is not None
        else set(master_rows["group"])
    )
    for group in group_names:
        companies = master_rows.loc[master_rows["group"] == group]
        group_rows = joined.loc[joined["group"] == group]
        count = len(group_rows)
        isin_rows = int(group_rows["mapping_method"].eq("isin_nse").sum())
        records.append(
            {
                "group": group,
                "companies_in_master": len(companies),
                "announcement_rows": count,
                "share_of_all_announcement_rows": count / total_rows if total_rows else 0.0,
                "share_with_nse_isin_match": isin_rows / count if count else 0.0,
            }
        )
    return pd.DataFrame.from_records(records), unknown_codes
