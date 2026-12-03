"""Backfill and incrementally collect BSE corporate announcements.

Phase: 1 | Requirements: F1, N3, N7
In: a configured date range and one-day BSE pages.
Out: immutable raw page JSON and month-partitioned normalized Parquet.
Rule: BSE dates are requested one day at a time; normalize only observed sample fields.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as datetime_time
from math import ceil
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd

from tremor.common.io import read_state, write_raw_json, write_state
from tremor.core.cancellation import check_cancelled
from tremor.core.config import TremorConfig
from tremor.core.http_retry import is_transient_http_error
from tremor.core.logging import get_logger
from tremor.ingest.bse_client import (
    BSEClient,
    BSEFactory,
    response_rows,
    response_total_rows,
)

log = get_logger(__name__)
ANNOUNCEMENT_COLUMNS = [
    "ann_id",
    "scrip_code",
    "security_name",
    "category",
    "subcategory",
    "headline",
    "news_time_ist",
    "dissemination_time_ist",
    "attachment_name",
    "pdf_url",
    "segment",
    "fetched_at",
    "raw_file",
]
_IST = ZoneInfo("Asia/Kolkata")
_ATTACHMENT_URL = "https://www.bseindia.com/xml-data/corpfiling/AttachLive/"
_WEEKDAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
CollectionMode = Literal["backfill", "incremental"]


@dataclass(frozen=True)
class DayRun:
    """Observable result for one calendar day handled by the collector."""

    trading_day: date
    status: Literal["completed", "pending", "skipped", "failed"]
    rows_fetched: int
    new_rows_stored: int
    pages: int
    retries: int
    duration_seconds: float


@dataclass(frozen=True)
class CollectionRun:
    """Totals and per-day results from one backfill or incremental run."""

    mode: CollectionMode
    days: tuple[DayRun, ...]
    rows_fetched: int
    new_rows_stored: int
    pages: int
    retries: int
    duration_seconds: float


@dataclass(frozen=True)
class _DayData:
    rows: pd.DataFrame
    rows_fetched: int
    pages: int
    retries: int
    rowcnt: int


class _DaySnapshotChangedError(ValueError):
    """Cached pages do not belong to a consistent exchange snapshot."""


class _DayCollectionError(RuntimeError):
    def __init__(
        self,
        cause: Exception,
        rows_fetched: int,
        pages: int,
        retries: int,
    ) -> None:
        super().__init__(str(cause))
        self.rows_fetched = rows_fetched
        self.pages = pages
        self.retries = retries


def _parse_ist(value: Any, field_name: str) -> datetime:
    if value is None or value == "":
        raise ValueError(f"BSE response field {field_name} is missing")
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"BSE response field {field_name} is not a valid timestamp") from error
    if pd.isna(timestamp):
        raise ValueError(f"BSE response field {field_name} is missing")
    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize(_IST)
    else:
        timestamp = timestamp.tz_convert(_IST)
    return cast(datetime, timestamp.to_pydatetime())


def _normalized_row(
    row: Mapping[str, Any],
    fetched_at: str,
    raw_file: Path,
) -> dict[str, Any]:
    news_time = _parse_ist(row.get("DT_TM"), "DT_TM")
    dissemination_time = _parse_ist(row.get("DissemDT"), "DissemDT")
    fetched_time = _parse_ist(fetched_at, "fetched_at")
    scrip_code = row.get("SCRIP_CD")
    headline = row.get("HEADLINE")
    ann_id_value = row.get("NEWSID")
    if ann_id_value is None or str(ann_id_value).strip() == "":
        fallback = "\x1f".join(
            (
                "" if scrip_code is None else str(scrip_code),
                dissemination_time.isoformat(),
                "" if headline is None else str(headline),
            )
        )
        ann_id = hashlib.sha256(fallback.encode("utf-8")).hexdigest()
    else:
        ann_id = str(ann_id_value)

    attachment_value = row.get("ATTACHMENTNAME")
    attachment_name = (
        str(attachment_value).strip()
        if attachment_value is not None and str(attachment_value).strip()
        else None
    )
    pdf_url = (
        f"{_ATTACHMENT_URL}{quote(attachment_name, safe='')}"
        if attachment_name is not None
        else None
    )
    return {
        "ann_id": ann_id,
        "scrip_code": scrip_code,
        "security_name": row.get("SLONGNAME"),
        "category": row.get("CATEGORYNAME"),
        "subcategory": row.get("SUBCATNAME"),
        "headline": headline,
        "news_time_ist": news_time,
        "dissemination_time_ist": dissemination_time,
        "attachment_name": attachment_name,
        "pdf_url": pdf_url,
        "segment": "equity",
        "fetched_at": fetched_time,
        "raw_file": str(raw_file),
    }


def _read_raw_page(path: Path) -> tuple[dict[str, Any], str]:
    envelope = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(envelope, dict):
        raise ValueError(f"Raw page envelope must be a JSON object: {path}")
    response = envelope.get("response")
    fetched_at = envelope.get("fetched_at")
    if not isinstance(response, dict) or not isinstance(fetched_at, str):
        raise ValueError(f"Raw page envelope is missing response or fetched_at: {path}")
    return response, fetched_at


def _page_path(day_directory: Path, page_no: int) -> Path:
    return day_directory / f"page_{page_no:04d}.json"


def _latest_page_path(day_directory: Path, page_no: int) -> Path | None:
    canonical = _page_path(day_directory, page_no)
    revisions = sorted((day_directory / "revisions").glob(f"fetched_at=*/page_{page_no:04d}.json"))
    candidates = ([canonical] if canonical.exists() else []) + revisions
    return candidates[-1] if candidates else None


def _persist_raw_page(
    day_directory: Path,
    page_no: int,
    response: dict[str, Any],
    fetched_at: datetime,
    request_params: Mapping[str, Any],
) -> Path:
    latest = _latest_page_path(day_directory, page_no)
    if latest is not None:
        old_response, _ = _read_raw_page(latest)
        if old_response == response:
            return latest
        revision_folder = (
            day_directory / "revisions" / f"fetched_at={fetched_at.strftime('%Y%m%dT%H%M%S%f%z')}"
        )
        destination = _page_path(revision_folder, page_no)
    else:
        destination = _page_path(day_directory, page_no)

    return write_raw_json(destination, response, request_params, fetched_at=fetched_at)


def _read_existing_months(directory: Path) -> pd.DataFrame:
    partitions = sorted(directory.glob("month=*/part.parquet"))
    if not partitions:
        return pd.DataFrame(columns=ANNOUNCEMENT_COLUMNS)
    frames = [pd.read_parquet(partition)[ANNOUNCEMENT_COLUMNS] for partition in partitions]
    return pd.concat(frames, ignore_index=True)


def _deduplicate(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame.reindex(columns=ANNOUNCEMENT_COLUMNS)
    ordered = frame.sort_values(
        ["ann_id", "dissemination_time_ist"],
        kind="stable",
        na_position="last",
    )
    return ordered.drop_duplicates(subset=["ann_id"], keep="first").reset_index(drop=True)


def _replace_month_partition(frame: pd.DataFrame, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".part-", suffix=".parquet", dir=destination.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        frame.to_parquet(temporary_path, index=False)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def _store_normalized(directory: Path, incoming: pd.DataFrame) -> int:
    if incoming.empty:
        return 0
    existing = _read_existing_months(directory)
    old_ids = set(existing["ann_id"].astype(str)) if not existing.empty else set()
    new_ids = set(incoming["ann_id"].astype(str)) - old_ids
    combined = _deduplicate(pd.concat([existing, incoming], ignore_index=True))

    month_values = combined["dissemination_time_ist"].map(lambda value: value.strftime("%Y-%m"))
    desired_months = set(month_values)
    for month, month_frame in combined.groupby(month_values, sort=True):
        destination = directory / f"month={month}" / "part.parquet"
        _replace_month_partition(month_frame, destination)

    for partition in directory.glob("month=*/part.parquet"):
        if partition.parent.name.removeprefix("month=") not in desired_months:
            partition.unlink()
            partition.parent.rmdir()
    return len(new_ids)


def _collect_day(
    cfg: TremorConfig,
    trading_day: date,
    *,
    reuse_existing: bool,
    client_factory: BSEFactory | None,
) -> _DayData:
    day_directory = (
        Path(cfg.paths.data_raw) / "bse_announcements" / f"date={trading_day.isoformat()}"
    )
    normalized_rows: list[dict[str, Any]] = []
    rows_fetched = 0
    pages = 0
    expected_total: int | None = None
    expected_pages = 1
    page_size = cfg.backfill.announcement_page_size
    page_no = 1
    first_failure: Exception | None = None

    client = BSEClient(cfg, client_factory=client_factory)
    try:
        with client:
            while page_no <= expected_pages:
                check_cancelled()
                raw_file = _latest_page_path(day_directory, page_no) if reuse_existing else None
                if raw_file is not None:
                    response, fetched_at = _read_raw_page(raw_file)
                else:
                    try:
                        response = client.announcements_page(page_no, trading_day)
                    except Exception as error:
                        if not is_transient_http_error(error) or expected_total is None:
                            raise
                        if first_failure is None:
                            first_failure = error
                        log.warning(
                            "BSE page exhausted retries for %s page %s: %s",
                            trading_day,
                            page_no,
                            error,
                        )
                        page_no += 1
                        continue
                    fetched_at_value = datetime.now(ZoneInfo(cfg.market.timezone))
                    request_params = {
                        "page_no": page_no,
                        "from_date": trading_day.isoformat(),
                        "to_date": trading_day.isoformat(),
                        "segment": "equity",
                    }
                    raw_file = _persist_raw_page(
                        day_directory, page_no, response, fetched_at_value, request_params
                    )
                    _, fetched_at = _read_raw_page(raw_file)

                page_rows = response_rows(response)
                page_total = response_total_rows(response)
                if expected_total is None:
                    expected_total = page_total
                    expected_pages = max(1, ceil(page_total / page_size))
                elif page_total != expected_total:
                    raise _DaySnapshotChangedError(
                        f"BSE ROWCNT changed while paging {trading_day}: "
                        f"{expected_total} -> {page_total}"
                    )
                expected_rows = min(page_size, expected_total - (page_no - 1) * page_size)
                if len(page_rows) != expected_rows:
                    raise _DaySnapshotChangedError(
                        f"BSE page {page_no} for {trading_day} has {len(page_rows)} rows; "
                        f"expected {expected_rows} at ROWCNT={expected_total}"
                    )
                rows_fetched += len(page_rows)
                pages += 1
                normalized_rows.extend(
                    _normalized_row(row, fetched_at, raw_file) for row in page_rows
                )
                page_no += 1
            if first_failure is not None:
                raise first_failure
            if pages != expected_pages or rows_fetched != expected_total:
                raise ValueError(f"BSE stored pages and rows do not match ROWCNT for {trading_day}")
    except Exception as error:
        raise _DayCollectionError(error, rows_fetched, pages, client.retry_count) from error

    frame = pd.DataFrame.from_records(normalized_rows, columns=ANNOUNCEMENT_COLUMNS)
    for column in ("news_time_ist", "dissemination_time_ist", "fetched_at"):
        frame[column] = pd.to_datetime(frame[column], utc=True).dt.tz_convert("Asia/Kolkata")
    return _DayData(frame, rows_fetched, pages, client.retry_count, rows_fetched)


def _calendar_days(
    start: date,
    end: date,
    weekdays: Sequence[str],
    *,
    include_weekends: bool,
) -> list[date]:
    days: list[date] = []
    current = start
    while current <= end:
        if include_weekends or _WEEKDAY_NAMES[current.weekday()] in weekdays:
            days.append(current)
        current += timedelta(days=1)
    return days


def _state_components(state: dict[str, Any]) -> tuple[set[str], set[str], dict[str, str]]:
    completed = state.get("completed_days", [])
    pending = state.get("pending_days", [])
    failed = state.get("failed_days", {})
    if not isinstance(completed, list) or not all(isinstance(day, str) for day in completed):
        raise ValueError("announcement state completed_days must be a list of ISO dates")
    if not isinstance(pending, list) or not all(isinstance(day, str) for day in pending):
        raise ValueError("announcement state pending_days must be a list of ISO dates")
    if not isinstance(failed, dict) or not all(
        isinstance(day, str) and isinstance(message, str) for day, message in failed.items()
    ):
        raise ValueError("announcement state failed_days must map ISO dates to error strings")
    return set(completed), set(pending), failed


def _can_mark_complete(trading_day: date, current_day: date, now: datetime) -> bool:
    if trading_day < current_day:
        return True
    return trading_day == current_day and now.time() >= datetime_time(21, 30)


def run_announcements(
    cfg: TremorConfig,
    mode: CollectionMode,
    *,
    force: bool = False,
    end: date | None = None,
    today: date | None = None,
    now: datetime | None = None,
    client_factory: BSEFactory | None = None,
) -> CollectionRun:
    """Run configured backfill or watermark-based incremental collection.

    ``today``, ``now`` and ``client_factory`` are injectable for deterministic,
    network-free tests.
    """
    started = time.perf_counter()
    timezone = ZoneInfo(cfg.market.timezone)
    if now is not None:
        clock_now = now
    elif today is not None:
        clock_now = datetime.combine(today, datetime_time(21, 30), tzinfo=timezone)
    else:
        clock_now = datetime.now(timezone)
    if clock_now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    clock_now = clock_now.astimezone(timezone)
    current_day = today or clock_now.date()
    state_path = Path(cfg.paths.announcement_state)
    state = read_state(state_path)
    completed_days, pending_days, failed_days = _state_components(state)
    refresh_days = set(state.get("refresh_days", []))
    day_details = state.setdefault("day_details", {})

    requested_end = end or (cfg.data.end_date if mode == "backfill" else current_day)
    effective_end = min(current_day, requested_end)
    start = cfg.data.start_date
    if mode == "backfill":
        days = _calendar_days(
            start,
            effective_end,
            cfg.schedule.weekdays,
            include_weekends=cfg.data.include_weekends,
        )
        if cfg.data.backfill_order == "newest_first":
            days.reverse()
    else:
        watermark_value = state.get("last_completed_day")
        if isinstance(watermark_value, str):
            start = date.fromisoformat(watermark_value) - timedelta(days=1)
        elif watermark_value is not None:
            raise ValueError("announcement state last_completed_day must be an ISO date")
        days = _calendar_days(
            start,
            effective_end,
            cfg.schedule.weekdays,
            include_weekends=cfg.data.include_weekends,
        )
        failed_dates = [
            date.fromisoformat(value)
            for value in failed_days
            if date.fromisoformat(value) <= effective_end
            and (
                cfg.data.include_weekends
                or _WEEKDAY_NAMES[date.fromisoformat(value).weekday()] in cfg.schedule.weekdays
            )
        ]
        days = sorted(set(days).union(failed_dates))

    log.info(
        "BSE announcements run started",
        extra={
            "ctx": {
                "mode": mode,
                "start_date": min(days, default=start).isoformat(),
                "end_date": effective_end.isoformat(),
                "requested_end_date": requested_end.isoformat(),
                "end_source": "explicit" if end else "config" if mode == "backfill" else "today",
                "state_file": str(state_path),
                "days": len(days),
            }
        },
    )
    day_runs: list[DayRun] = []
    normalized_directory = Path(cfg.paths.data_interim) / "announcements"
    for trading_day in days:
        iso_day = trading_day.isoformat()
        can_mark_complete = _can_mark_complete(trading_day, current_day, clock_now)
        if not can_mark_complete:
            refresh_days.add(iso_day)
            completed_days.discard(iso_day)
            pending_days.add(iso_day)
        if mode == "backfill" and iso_day in completed_days and not force:
            result = DayRun(trading_day, "skipped", 0, 0, 0, 0, 0.0)
            day_runs.append(result)
            log.info(
                "Skipped completed BSE day",
                extra={
                    "ctx": {
                        "day": iso_day,
                        "rows_fetched": 0,
                        "new_rows_stored": 0,
                        "pages": 0,
                        "retries": 0,
                        "duration_seconds": 0.0,
                    }
                },
            )
            continue

        day_started = time.perf_counter()
        day_data: _DayData | None = None
        try:
            check_cancelled()
            day_data = _collect_day(
                cfg,
                trading_day,
                reuse_existing=(mode == "backfill" and not force and iso_day not in refresh_days),
                client_factory=client_factory,
            )
            new_rows = _store_normalized(normalized_directory, day_data.rows)
            day_details[iso_day] = {
                "rowcnt": day_data.rowcnt,
                "pages_expected": max(
                    1, ceil(day_data.rowcnt / cfg.backfill.announcement_page_size)
                ),
                "pages_fetched": day_data.pages,
                "rows_stored": day_data.rows_fetched,
                "normalized_unique_rows": int(day_data.rows["ann_id"].nunique()),
            }
            if can_mark_complete:
                refresh_days.discard(iso_day)
                completed_days.add(iso_day)
                pending_days.discard(iso_day)
            else:
                completed_days.discard(iso_day)
                pending_days.add(iso_day)
            failed_days.pop(iso_day, None)
            state["refresh_days"] = sorted(refresh_days)
            state["completed_days"] = sorted(completed_days)
            state["pending_days"] = sorted(pending_days)
            state["failed_days"] = failed_days
            if completed_days:
                state["last_completed_day"] = max(completed_days)
            else:
                state.pop("last_completed_day", None)
            write_state(state_path, state)
            result = DayRun(
                trading_day,
                "completed" if can_mark_complete else "pending",
                day_data.rows_fetched,
                new_rows,
                day_data.pages,
                day_data.retries,
                time.perf_counter() - day_started,
            )
        except KeyboardInterrupt:
            if iso_day not in completed_days:
                pending_days.add(iso_day)
                state["pending_days"] = sorted(pending_days)
                state["refresh_days"] = sorted(refresh_days)
                write_state(state_path, state)
            raise
        except Exception as error:
            root_error = (
                error.__cause__
                if isinstance(error, _DayCollectionError) and error.__cause__ is not None
                else error
            )
            if isinstance(root_error, _DaySnapshotChangedError):
                refresh_days.add(iso_day)
            if mode == "backfill":
                completed_days.discard(iso_day)
            state["refresh_days"] = sorted(refresh_days)
            failed_days[iso_day] = f"{type(root_error).__name__}: {root_error}"
            state["completed_days"] = sorted(completed_days)
            state["pending_days"] = sorted(pending_days)
            state["failed_days"] = failed_days
            if completed_days:
                state["last_completed_day"] = max(completed_days)
            else:
                state.pop("last_completed_day", None)
            write_state(state_path, state)
            rows_fetched = day_data.rows_fetched if day_data is not None else 0
            pages = day_data.pages if day_data is not None else 0
            retries = day_data.retries if day_data is not None else 0
            if isinstance(error, _DayCollectionError):
                rows_fetched = error.rows_fetched
                pages = error.pages
                retries = error.retries
            result = DayRun(
                trading_day,
                "failed",
                rows_fetched,
                0,
                pages,
                retries,
                time.perf_counter() - day_started,
            )
            log.exception(
                "BSE announcements day failed; recorded for retry",
                extra={
                    "ctx": {
                        "day": iso_day,
                        "rows_fetched": result.rows_fetched,
                        "new_rows_stored": result.new_rows_stored,
                        "pages": result.pages,
                        "retries": result.retries,
                        "duration_seconds": result.duration_seconds,
                    }
                },
            )

        day_runs.append(result)
        log.info(
            "BSE announcements day result",
            extra={
                "ctx": {
                    "day": iso_day,
                    "status": result.status,
                    "rows_fetched": result.rows_fetched,
                    "new_rows_stored": result.new_rows_stored,
                    "pages": result.pages,
                    "retries": result.retries,
                    "duration_seconds": result.duration_seconds,
                }
            },
        )

    duration = time.perf_counter() - started
    summary = CollectionRun(
        mode=mode,
        days=tuple(day_runs),
        rows_fetched=sum(item.rows_fetched for item in day_runs),
        new_rows_stored=sum(item.new_rows_stored for item in day_runs),
        pages=sum(item.pages for item in day_runs),
        retries=sum(item.retries for item in day_runs),
        duration_seconds=duration,
    )
    log.info(
        "BSE announcements run finished",
        extra={
            "ctx": {
                "mode": mode,
                "rows_fetched": summary.rows_fetched,
                "new_rows_stored": summary.new_rows_stored,
                "pages": summary.pages,
                "retries": summary.retries,
                "duration_seconds": summary.duration_seconds,
                "failed_days": sum(item.status == "failed" for item in summary.days),
            }
        },
    )
    return summary


def collect_announcements(
    cfg: TremorConfig, start: date, end: date, exchange: str = "BSE"
) -> pd.DataFrame:
    """Collect and return normalized rows for a bounded date range.

    This compatibility entry point always uses BSE and writes raw/interim artifacts; callers
    should prefer :func:`run_announcements` for watermark management.
    """
    if exchange != "BSE":
        raise ValueError("Only BSE announcement collection is implemented")
    if end < start:
        raise ValueError("end must not be before start")
    output: list[pd.DataFrame] = []
    for trading_day in _calendar_days(
        start,
        end,
        cfg.schedule.weekdays,
        include_weekends=cfg.data.include_weekends,
    ):
        result = _collect_day(cfg, trading_day, reuse_existing=True, client_factory=None)
        _store_normalized(Path(cfg.paths.data_interim) / "announcements", result.rows)
        output.append(result.rows)
    return (
        pd.concat(output, ignore_index=True)
        if output
        else pd.DataFrame(columns=ANNOUNCEMENT_COLUMNS)
    )
