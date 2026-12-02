"""Collect dated BSE security and corporate-action snapshots.

Phase: 1 | Requirements: F4, N3, N7
In: BSE listSecurities/actions responses, observed before field normalization.
Out: immutable raw JSON and dated securities/action Parquet tables.
Rule: Preserve old master snapshots and never infer fields absent from BSE responses.
"""

from __future__ import annotations

import json
import math
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from tremor.common.io import write_raw_json
from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.ingest.bse_client import BSEClient, BSEFactory

log = get_logger(__name__)
MASTER_COLUMNS = [
    "scrip_code",
    "symbol",
    "company_name",
    "isin",
    "industry",
    "market_cap",
    "group",
    "status",
    "snapshot_date",
    "fetched_at",
    "raw_file",
]
CORPORATE_ACTION_COLUMNS = [
    "scrip_code",
    "short_name",
    "long_name",
    "ex_date",
    "purpose",
    "action_type",
    "record_date",
    "payment_date",
    "fetched_at",
    "raw_file",
    "source",
]
_IST = ZoneInfo("Asia/Kolkata")
_SECURITY_FIELDS = (
    "SCRIP_CD",
    "scrip_id",
    "Issuer_Name",
    "ISIN_NUMBER",
    "INDUSTRY",
    "Mktcap",
    "GROUP",
    "Status",
)
_ACTION_FIELDS = ("scrip_code", "short_name", "long_name", "Ex_date", "exdate", "Purpose")


def _read_raw_response(path: Path) -> tuple[Any, datetime]:
    envelope = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(envelope, dict):
        raise ValueError(f"Raw response envelope must be an object: {path}")
    response = envelope.get("response")
    fetched_value = envelope.get("fetched_at")
    if not isinstance(fetched_value, str):
        raise ValueError(f"Raw response is missing fetched_at: {path}")
    fetched_at = datetime.fromisoformat(fetched_value)
    if fetched_at.tzinfo is None or fetched_at.utcoffset() is None:
        raise ValueError(f"Raw fetched_at must be timezone-aware: {path}")
    return response, fetched_at


def _atomic_parquet(frame: pd.DataFrame, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".table-", suffix=".parquet", dir=destination.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        frame.to_parquet(temporary_path, index=False)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def _parse_market_cap(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Observed BSE Mktcap is not numeric: {value!r}") from error
    if not math.isfinite(number):
        raise ValueError(f"Observed BSE Mktcap is not finite: {value!r}")
    return number


def _normalize_securities(
    rows: list[dict[str, Any]],
    snapshot_date: date,
    fetched_at: datetime,
    raw_file: Path,
    requested_group: str,
    requested_status: str,
) -> pd.DataFrame:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        missing = [field for field in _SECURITY_FIELDS if field not in row]
        if missing:
            raise ValueError(f"BSE listSecurities row is missing observed fields: {missing}")
        if str(row["GROUP"]).upper() != requested_group.upper():
            raise ValueError(
                f"BSE listSecurities returned group {row['GROUP']!r} "
                f"for requested group {requested_group!r}"
            )
        if str(row["Status"]).casefold() != requested_status.casefold():
            raise ValueError(
                f"BSE listSecurities returned status {row['Status']!r} "
                f"for requested status {requested_status!r}"
            )
        normalized.append(
            {
                "scrip_code": str(row["SCRIP_CD"]),
                "symbol": str(row["scrip_id"]),
                "company_name": row["Issuer_Name"],
                "isin": row["ISIN_NUMBER"],
                "industry": row["INDUSTRY"],
                "market_cap": _parse_market_cap(row["Mktcap"]),
                "group": row["GROUP"],
                "status": row["Status"],
                "snapshot_date": snapshot_date,
                "fetched_at": fetched_at,
                "raw_file": str(raw_file),
            }
        )
    return pd.DataFrame.from_records(normalized, columns=MASTER_COLUMNS)


def build_company_master(
    cfg: TremorConfig,
    symbols: list[str] | None = None,
    *,
    snapshot_date: date | None = None,
    groups: list[str] | None = None,
    statuses: list[str] | None = None,
    client_factory: BSEFactory | None = None,
) -> pd.DataFrame:
    """Fetch or reuse today's BSE security snapshot and append it to the master table.

    BSE ``Issuer_Name`` supplies the normalized company name; ``Scrip_Name`` remains available
    verbatim in the raw response. ``industry`` is kept nullable because BSE may return nulls.
    """
    as_of = snapshot_date or datetime.now(ZoneInfo(cfg.market.timezone)).date()
    requested_groups = list(dict.fromkeys(groups if groups is not None else cfg.universe.groups))
    if not requested_groups or any(not group.strip() for group in requested_groups):
        raise ValueError("At least one non-empty BSE group must be requested")
    requested_statuses = list(dict.fromkeys(statuses or cfg.master.statuses))
    if not requested_statuses or any(
        status.casefold() not in {"active", "suspended", "delisted"}
        for status in requested_statuses
    ):
        raise ValueError("Master statuses must be active, suspended, or delisted")
    table_path = Path(cfg.paths.data_interim) / "master" / "securities.parquet"
    existing = (
        pd.read_parquet(table_path) if table_path.exists() else pd.DataFrame(columns=MASTER_COLUMNS)
    )
    existing_dates = (
        pd.to_datetime(existing["snapshot_date"]).dt.date
        if not existing.empty
        else pd.Series(dtype="object")
    )
    saved = existing.loc[existing_dates == as_of].copy()
    saved_pairs = (
        {
            (str(row.group).upper(), str(row.status).casefold())
            for row in saved[["group", "status"]].itertuples(index=False)
        }
        if not saved.empty
        else set()
    )
    legacy_raw = (
        Path(cfg.paths.data_raw)
        / "bse_master"
        / f"snapshot_date={as_of.isoformat()}"
        / "securities.json"
    )

    incoming_frames: list[pd.DataFrame] = []
    for status in requested_statuses:
        for group in requested_groups:
            if (group.upper(), status.casefold()) in saved_pairs:
                continue
            raw_path = (
                Path(cfg.paths.data_raw)
                / "bse_master"
                / f"snapshot_date={as_of.isoformat()}"
                / f"status={status.casefold()}"
                / f"group={group.upper()}"
                / "securities.json"
            )
            request_params = {
                "method": "listSecurities",
                "group": group,
                "status": status,
                "segment": cfg.master.segment,
            }
            if raw_path.exists():
                response, fetched_at = _read_raw_response(raw_path)
            elif status.casefold() == "active" and group.upper() == "A" and legacy_raw.exists():
                response, fetched_at = _read_raw_response(legacy_raw)
                raw_path = legacy_raw
            else:
                client = BSEClient(cfg, client_factory=client_factory)
                with client:
                    response = client.list_securities(
                        group=group,
                        status=status,
                        segment=cfg.master.segment,
                    )
                fetched_at = datetime.now(ZoneInfo(cfg.market.timezone))
                write_raw_json(raw_path, response, request_params, fetched_at=fetched_at)
            if not isinstance(response, list) or any(not isinstance(row, dict) for row in response):
                raise ValueError(
                    "BSE listSecurities response must be a list of security dictionaries"
                )
            incoming_frames.append(
                _normalize_securities(response, as_of, fetched_at, raw_path, group, status)
            )

    incoming = (
        pd.concat(incoming_frames, ignore_index=True)
        if incoming_frames
        else pd.DataFrame(columns=MASTER_COLUMNS)
    )
    if not incoming.empty:
        combined = pd.concat([existing, incoming], ignore_index=True)
        status_counts = combined.groupby(["scrip_code", "snapshot_date"])["status"].nunique()
        if status_counts.gt(1).any():
            raise ValueError("BSE returned conflicting statuses for a scrip in one snapshot")
        combined = combined.drop_duplicates(["scrip_code", "snapshot_date"], keep="last")
        combined["snapshot_date"] = pd.to_datetime(combined["snapshot_date"]).dt.date
        _atomic_parquet(combined[MASTER_COLUMNS], table_path)
    selected = pd.concat([saved, incoming], ignore_index=True)
    selected = selected.drop_duplicates(["scrip_code", "snapshot_date"], keep="last")
    selected = selected.loc[
        selected["group"]
        .astype(str)
        .str.upper()
        .isin({group.upper() for group in requested_groups})
    ]
    log.info(
        "Stored BSE company master snapshot",
        extra={
            "ctx": {
                "snapshot_date": as_of.isoformat(),
                "rows": len(incoming),
                "groups": requested_groups,
                "statuses": requested_statuses,
            }
        },
    )
    return _filter_symbols(selected, symbols)


def valid_bse_groups() -> tuple[str, ...]:
    """Return group codes accepted by the installed BSE library.

    The installed ``bse.constants`` exposes no group enum; ``BSE.valid_groups`` is the
    package's authoritative validation list used by ``listSecurities``.
    """
    from bse import BSE

    groups = getattr(BSE, "valid_groups", None)
    if groups is None:
        instance = BSE(download_folder="artifacts/bse_downloads")
        try:
            groups = getattr(instance, "valid_groups", None)
        finally:
            session = getattr(instance, "session", None)
            if session is not None:
                session.close()
    if not isinstance(groups, (tuple, list)) or not groups:
        raise RuntimeError("Installed bse package does not expose its valid security groups")
    return tuple(str(group) for group in groups)


def _filter_symbols(frame: pd.DataFrame, symbols: list[str] | None) -> pd.DataFrame:
    if symbols is None:
        return frame.reset_index(drop=True)
    requested = {str(symbol) for symbol in symbols}
    return frame.loc[
        frame["symbol"].astype(str).isin(requested)
        | frame["scrip_code"].astype(str).isin(requested)
    ].reset_index(drop=True)


def _parse_bse_date(value: Any, field: str) -> date:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"BSE corporate action field {field} is missing")
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except ValueError as error:
        raise ValueError(f"BSE corporate action field {field} must use YYYYMMDD") from error


def _action_type(purpose: Any) -> str:
    if not isinstance(purpose, str):
        return "other"
    folded = purpose.casefold()
    if "bonus" in folded:
        return "bonus"
    if "split" in folded:
        return "split"
    if "dividend" in folded:
        return "dividend"
    return "other"


def _normalize_actions(
    rows: list[dict[str, Any]], fetched_at: datetime, raw_file: Path
) -> pd.DataFrame:
    normalized: list[dict[str, Any]] = []
    for row in rows:
        missing = [field for field in _ACTION_FIELDS if field not in row]
        if missing:
            raise ValueError(f"BSE actions row is missing observed fields: {missing}")
        ex_date = _parse_bse_date(row["exdate"], "exdate")
        display_date = row["Ex_date"]
        if isinstance(display_date, str) and display_date.strip():
            try:
                if datetime.strptime(display_date, "%d %b %Y").date() != ex_date:
                    raise ValueError("BSE Ex_date and exdate disagree")
            except ValueError as error:
                raise ValueError("BSE Ex_date is not consistent with observed exdate") from error
        normalized.append(
            {
                "scrip_code": str(row["scrip_code"]),
                "short_name": row["short_name"],
                "long_name": row["long_name"],
                "ex_date": ex_date,
                "purpose": row["Purpose"],
                "action_type": _action_type(row["Purpose"]),
                "record_date": row.get("RD_Date"),
                "payment_date": row.get("payment_date"),
                "fetched_at": fetched_at,
                "raw_file": str(raw_file),
                "source": "BSE",
            }
        )
    return pd.DataFrame.from_records(normalized, columns=CORPORATE_ACTION_COLUMNS)


def collect_corporate_actions(
    cfg: TremorConfig,
    start: date,
    end: date,
    *,
    client_factory: BSEFactory | None = None,
) -> pd.DataFrame:
    """Collect BSE corporate actions by ex-date, preserving raw responses and history."""
    if end < start:
        raise ValueError("end must not be before start")
    raw_path = (
        Path(cfg.paths.data_raw)
        / "bse_corporate_actions"
        / f"from={start.isoformat()}"
        / f"to={end.isoformat()}"
        / "actions.json"
    )
    request_params = {
        "method": "actions",
        "segment": "equity",
        "from_date": start.isoformat(),
        "to_date": end.isoformat(),
        "by_date": "ex",
    }
    if raw_path.exists():
        response, fetched_at = _read_raw_response(raw_path)
    else:
        client = BSEClient(cfg, client_factory=client_factory)
        with client:
            response = client.corporate_actions(start, end, by_date="ex")
        fetched_at = datetime.now(ZoneInfo(cfg.market.timezone))
        write_raw_json(raw_path, response, request_params, fetched_at=fetched_at)
    if not isinstance(response, list) or any(not isinstance(row, dict) for row in response):
        raise ValueError("BSE actions response must be a list of action dictionaries")

    incoming = _normalize_actions(response, fetched_at, raw_path)
    table_path = Path(cfg.paths.data_interim) / "corporate_actions" / "bse_actions.parquet"
    if table_path.exists():
        existing = pd.read_parquet(table_path)
        combined = pd.concat([existing, incoming], ignore_index=True)
    else:
        combined = incoming
    if not combined.empty:
        combined = combined.sort_values("fetched_at", kind="stable").drop_duplicates(
            ["scrip_code", "ex_date", "purpose"], keep="last"
        )
        combined["ex_date"] = pd.to_datetime(combined["ex_date"]).dt.date
        _atomic_parquet(combined[CORPORATE_ACTION_COLUMNS], table_path)
    elif not table_path.exists():
        _atomic_parquet(incoming, table_path)
    log.info(
        "Stored BSE corporate actions",
        extra={
            "ctx": {
                "from_date": start.isoformat(),
                "to_date": end.isoformat(),
                "rows": len(incoming),
                "raw_file": str(raw_path),
            }
        },
    )
    return incoming


def shares_as_of(master: pd.DataFrame, ticker: str, on: pd.Timestamp) -> float:
    """Return shares from a separate point-in-time shares table, when one is provided."""
    required = {"ticker", "shares_out", "valid_from", "valid_to"}
    if not required.issubset(master.columns):
        raise ValueError("BSE securities snapshots do not provide point-in-time shares_out")
    on_date = on.date()
    valid_from = pd.to_datetime(master["valid_from"]).dt.date
    valid_to = pd.to_datetime(master["valid_to"], errors="coerce").dt.date
    selected = master.loc[
        (master["ticker"].astype(str) == ticker)
        & (valid_from <= on_date)
        & (valid_to.isna() | (valid_to > on_date))
    ]
    if selected.empty:
        raise LookupError(f"No shares outstanding for {ticker} on {on_date}")
    return float(selected.iloc[-1]["shares_out"])
