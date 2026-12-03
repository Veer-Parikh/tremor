"""Download and extract BSE announcement PDFs for the configured universe.

Phase: 1 | Requirements: F1, F2, N3, N7
In: in-universe normalized announcements with their observed attachment URLs.
Out: immutable raw PDFs, an attempt manifest, and extracted interim text records.
Rule: Fetch serially with configured politeness; never overwrite a raw PDF or OCR a page.
"""

from __future__ import annotations

import hashlib
import os
import random
import re
import tempfile
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Literal, Protocol, cast
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from tremor.core.cancellation import check_cancelled
from tremor.core.config import TremorConfig
from tremor.core.http_retry import track_request_retries
from tremor.core.logging import get_logger
from tremor.ingest.universe import build_in_universe_announcements

log = get_logger(__name__)
_IST = ZoneInfo("Asia/Kolkata")
_PDF_REQUEST_LOCK = threading.Lock()
_LAST_PDF_REQUEST_STARTED: float | None = None
MANIFEST_COLUMNS = [
    "ann_id",
    "url_used",
    "http_status",
    "content_type",
    "bytes",
    "sha256",
    "fetched_at",
    "status",
]
TEXT_COLUMNS = [
    "ann_id",
    "text",
    "n_pages",
    "n_chars",
    "parser",
    "status",
    "sha256",
    "extracted_at",
    "cid_ratio",
    "n_alpha_chars",
    "readable",
    "body_text",
]


class PDFResponse(Protocol):
    """Minimum response shape consumed by the PDF downloader."""

    status_code: int
    headers: Mapping[str, Any]

    def iter_content(self, chunk_size: int = 1) -> Iterator[bytes]: ...

    def close(self) -> None: ...


PDFGetter = Callable[..., PDFResponse]


@dataclass(frozen=True)
class PDFCollectionResult:
    """Summary of a saved-week PDF collection and extraction run."""

    announcements: int
    manifest: pd.DataFrame
    extracted_text: pd.DataFrame


def _manifest_path(cfg: TremorConfig) -> Path:
    return Path(cfg.paths.data_interim) / "announcement_text" / "manifest.parquet"


def _text_path(cfg: TremorConfig) -> Path:
    return Path(cfg.paths.data_interim) / "announcement_text" / "part.parquet"


def _requests_get(url: str, **kwargs: Any) -> PDFResponse:
    """Adapt requests.get to the small response protocol used by the collector."""
    return cast(PDFResponse, requests.get(url, **kwargs))


def _read_parquet(path: Path, columns: list[str]) -> pd.DataFrame:
    return pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=columns)


def _atomic_parquet(frame: pd.DataFrame, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".pdf-", suffix=".parquet", dir=destination.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        frame.to_parquet(temporary_path, index=False)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def _append_manifest(cfg: TremorConfig, rows: list[dict[str, Any]]) -> pd.DataFrame:
    if not rows:
        return _read_parquet(_manifest_path(cfg), MANIFEST_COLUMNS)
    path = _manifest_path(cfg)
    previous = _read_parquet(path, MANIFEST_COLUMNS)
    current = pd.DataFrame.from_records(rows, columns=MANIFEST_COLUMNS)
    combined = pd.concat([previous, current], ignore_index=True)
    _atomic_parquet(combined[MANIFEST_COLUMNS], path)
    return combined


def _strip_boilerplate(text: str) -> str:
    """Drop the exchange address and salutation before an observed Sub/Subject line."""
    lines = text.splitlines()
    subject_index = next(
        (
            index
            for index, line in enumerate(lines)
            if re.match(r"^\s*(?:sub|subject)\s*:", line, flags=re.IGNORECASE)
        ),
        None,
    )
    if subject_index is not None:
        lines = lines[subject_index:]
    while lines and (
        not lines[0].strip()
        or re.match(
            r"^\s*dear\s+(?:sir|sirs|madam|sir/madam)\b",
            lines[0],
            flags=re.IGNORECASE,
        )
    ):
        lines.pop(0)
    return "\n".join(lines).strip()


def _text_quality(text: str, cfg: TremorConfig) -> dict[str, Any]:
    tokens = re.findall(r"\b\w+\b", text, flags=re.UNICODE)
    cid_count = len(re.findall(r"\(cid:", text, flags=re.IGNORECASE))
    cid_ratio = cid_count / max(len(tokens), 1)
    alpha_count = sum(character.isalpha() for character in text)
    return {
        "cid_ratio": cid_ratio,
        "n_alpha_chars": alpha_count,
        "readable": cid_ratio <= cfg.pdf.cid_ratio_threshold
        and alpha_count >= cfg.pdf.min_alpha_chars,
        "body_text": _strip_boilerplate(text),
    }


def _complete_text_record(row: dict[str, Any], cfg: TremorConfig) -> dict[str, Any]:
    completed = dict(row)
    value = completed.get("text")
    text = value if isinstance(value, str) else ""
    completed["text"] = text
    completed.update(_text_quality(text, cfg))
    return completed


def _read_text_table(cfg: TremorConfig) -> pd.DataFrame:
    path = _text_path(cfg)
    if not path.exists():
        return pd.DataFrame(columns=TEXT_COLUMNS)
    frame = pd.read_parquet(path)
    upgraded = _enrich_text_frame(frame, cfg)
    schema_changed = list(frame.columns) != TEXT_COLUMNS
    quality_changed = not schema_changed and any(
        not frame[column].reset_index(drop=True).equals(upgraded[column].reset_index(drop=True))
        for column in ("cid_ratio", "n_alpha_chars", "readable", "body_text")
    )
    if schema_changed or quality_changed:
        _atomic_parquet(upgraded, path)
    return upgraded


def _enrich_text_frame(frame: pd.DataFrame, cfg: TremorConfig) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=TEXT_COLUMNS)
    records = [_complete_text_record(row, cfg) for row in frame.to_dict("records")]
    return pd.DataFrame.from_records(records, columns=TEXT_COLUMNS)


def _upsert_text(cfg: TremorConfig, row: dict[str, Any]) -> pd.DataFrame:
    path = _text_path(cfg)
    previous = _enrich_text_frame(_read_parquet(path, TEXT_COLUMNS), cfg)
    completed = _complete_text_record(row, cfg)
    current = pd.DataFrame.from_records([completed], columns=TEXT_COLUMNS)
    combined = pd.concat([previous.loc[previous["ann_id"] != row["ann_id"]], current])
    combined = combined.drop_duplicates("ann_id", keep="last").reset_index(drop=True)
    _atomic_parquet(combined[TEXT_COLUMNS], path)
    return combined


def _aware_now() -> datetime:
    return datetime.now(_IST)


def _manifest_row(
    ann_id: str,
    url: str | None,
    *,
    http_status: int | None,
    content_type: str | None,
    byte_count: int,
    digest: str | None,
    status: str,
    fetched_at: datetime | None = None,
) -> dict[str, Any]:
    return {
        "ann_id": ann_id,
        "url_used": url,
        "http_status": http_status,
        "content_type": content_type,
        "bytes": byte_count,
        "sha256": digest,
        "fetched_at": fetched_at or _aware_now(),
        "status": status,
    }


def _safe_attachment_name(value: object) -> str:
    """Reject paths and traversal in an exchange-provided attachment name."""
    name = str(value).strip().replace("\\", "/")
    if not name or name in {".", ".."} or PurePosixPath(name).name != name:
        raise ValueError(f"Unsafe BSE attachment name: {value!r}")
    return name


def _raw_path(cfg: TremorConfig, attachment_name: str, publication_day: date) -> Path:
    return (
        Path(cfg.paths.data_raw)
        / "pdfs"
        / f"{publication_day.year:04d}"
        / f"{publication_day.month:02d}"
        / attachment_name
    )


def _alternate_history_url(url: str) -> str | None:
    parsed = urlparse(url)
    marker = "/xml-data/corpfiling/AttachLive/"
    if marker not in parsed.path:
        return None
    return parsed._replace(
        path=parsed.path.replace(marker, "/xml-data/corpfiling/AttachHis/", 1)
    ).geturl()


@track_request_retries
def _get_with_retries(
    cfg: TremorConfig,
    url: str,
    getter: PDFGetter,
    ann_id: str,
) -> tuple[PDFResponse | None, list[dict[str, Any]]]:
    """Fetch one URL and retain a manifest row for each transient retry attempt."""
    retry_rows: list[dict[str, Any]] = []

    def record_retry(state: RetryCallState) -> None:
        retry_rows.append(
            _manifest_row(
                ann_id,
                url,
                http_status=None,
                content_type=None,
                byte_count=0,
                digest=None,
                status="http_error",
            )
        )

    retrying = Retrying(
        retry=retry_if_exception_type((TimeoutError, ConnectionError)),
        wait=wait_exponential_jitter(
            initial=cfg.data.retry_initial_wait_seconds,
            max=cfg.data.retry_max_wait_seconds,
            jitter=cfg.data.retry_jitter_seconds,
        ),
        stop=stop_after_attempt(cfg.data.max_retries + 1),
        before_sleep=record_retry,
        reraise=True,
    )
    try:
        for attempt in retrying:
            with attempt:
                global _LAST_PDF_REQUEST_STARTED
                with _PDF_REQUEST_LOCK:
                    now = time.monotonic()
                    if _LAST_PDF_REQUEST_STARTED is not None and cfg.data.request_delay_seconds:
                        remaining = cfg.data.request_delay_seconds - (
                            now - _LAST_PDF_REQUEST_STARTED
                        )
                        if remaining > 0:
                            time.sleep(remaining)
                    _LAST_PDF_REQUEST_STARTED = time.monotonic()
                try:
                    response = getter(
                        url,
                        headers={"User-Agent": cfg.master.user_agent},
                        timeout=cfg.data.request_timeout_seconds,
                        stream=True,
                    )
                except requests.exceptions.Timeout as error:
                    raise TimeoutError(str(error)) from error
                except requests.exceptions.ConnectionError as error:
                    raise ConnectionError(str(error)) from error
                return response, retry_rows
    except (TimeoutError, ConnectionError):
        retry_rows.append(
            _manifest_row(
                ann_id,
                url,
                http_status=None,
                content_type=None,
                byte_count=0,
                digest=None,
                status="http_error",
            )
        )
        return None, retry_rows
    raise RuntimeError("PDF retry loop ended without a response")


def _atomic_raw_pdf(destination: Path, payload: bytes) -> Path:
    """Store PDF bytes without replacing an existing raw file."""
    digest = hashlib.sha256(payload).hexdigest()
    target = destination
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        target = target.with_name(f"{target.stem}.{digest[:12]}{target.suffix}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".pdf-", suffix=".tmp", dir=target.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
        temporary.write(payload)
        temporary.flush()
        os.fsync(temporary.fileno())
    try:
        try:
            os.link(temporary_path, target)
        except FileExistsError:
            if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                raise
    finally:
        temporary_path.unlink(missing_ok=True)
    return target


def _find_raw_pdf(destination: Path, digest: str) -> Path | None:
    """Find a previously stored immutable response, including a hash-suffixed collision file."""
    candidates = [destination]
    candidates.extend(sorted(destination.parent.glob(f"{destination.stem}.*{destination.suffix}")))
    for candidate in candidates:
        if candidate.is_file() and hashlib.sha256(candidate.read_bytes()).hexdigest() == digest:
            return candidate
    return None


def _download_pdf(
    cfg: TremorConfig,
    ann_id: str,
    url: str,
    destination: Path,
    getter: PDFGetter,
    *,
    archive_first: bool,
) -> tuple[Path | None, str | None, list[dict[str, Any]]]:
    """Try the preferred endpoint, falling back if it reports the attachment is missing."""
    manifest_rows: list[dict[str, Any]] = []
    urls = [url]
    history_url = _alternate_history_url(url)
    if history_url is not None:
        urls.append(history_url)
    if archive_first:
        urls.reverse()

    for candidate_url in urls:
        response, retries = _get_with_retries(cfg, candidate_url, getter, ann_id)
        manifest_rows.extend(retries)
        if response is None:
            break
        try:
            status_code = int(response.status_code)
            content_type = response.headers.get("Content-Type")
            if status_code != 200:
                manifest_rows.append(
                    _manifest_row(
                        ann_id,
                        candidate_url,
                        http_status=status_code,
                        content_type=content_type,
                        byte_count=0,
                        digest=None,
                        status="http_error",
                    )
                )
                if status_code in (404, 410):
                    continue
                break

            declared_length = response.headers.get("Content-Length")
            if declared_length:
                try:
                    is_over_limit = int(declared_length) > cfg.pdf.max_bytes
                except ValueError:
                    is_over_limit = False
                if is_over_limit:
                    manifest_rows.append(
                        _manifest_row(
                            ann_id,
                            candidate_url,
                            http_status=status_code,
                            content_type=content_type,
                            byte_count=int(declared_length),
                            digest=None,
                            status="too_large",
                        )
                    )
                    break

            chunks: list[bytes] = []
            total_bytes = 0
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                total_bytes += len(chunk)
                if total_bytes > cfg.pdf.max_bytes:
                    manifest_rows.append(
                        _manifest_row(
                            ann_id,
                            candidate_url,
                            http_status=status_code,
                            content_type=content_type,
                            byte_count=total_bytes,
                            digest=None,
                            status="too_large",
                        )
                    )
                    return None, None, manifest_rows
                chunks.append(chunk)
            payload = b"".join(chunks)
            digest = hashlib.sha256(payload).hexdigest()
            content_is_pdf = bool(
                content_type and "application/pdf" in content_type.casefold()
            ) or payload.startswith(b"%PDF-")
            if not content_is_pdf:
                manifest_rows.append(
                    _manifest_row(
                        ann_id,
                        candidate_url,
                        http_status=status_code,
                        content_type=content_type,
                        byte_count=len(payload),
                        digest=digest,
                        status="not_pdf",
                    )
                )
                break
            stored_path = _atomic_raw_pdf(destination, payload)
            manifest_rows.append(
                _manifest_row(
                    ann_id,
                    candidate_url,
                    http_status=status_code,
                    content_type=content_type,
                    byte_count=len(payload),
                    digest=digest,
                    status="ok",
                )
            )
            return stored_path, digest, manifest_rows
        finally:
            response.close()
    return None, None, manifest_rows


def _extract_text(path: Path, cfg: TremorConfig) -> dict[str, Any]:
    """Extract text with pdfplumber, then PyMuPDF; do not OCR image-only pages."""
    try:
        import pdfplumber
        import pymupdf
    except ImportError as error:
        raise RuntimeError("PDF extraction requires pdfplumber and PyMuPDF") from error

    try:
        document = pymupdf.open(str(path))
        page_count = len(document)
        if document.needs_pass:
            document.close()
            return {
                "text": "",
                "n_pages": page_count,
                "n_chars": 0,
                "parser": None,
                "status": "encrypted",
            }
        document.close()
    except Exception as error:
        log.warning(
            "Could not open downloaded PDF", extra={"ctx": {"path": str(path), "error": str(error)}}
        )
        return {
            "text": "",
            "n_pages": 0,
            "n_chars": 0,
            "parser": None,
            "status": "corrupt",
        }

    pages_to_read = min(page_count, cfg.pdf.max_pages)
    try:
        with pdfplumber.open(str(path)) as pdf:
            text = "\n".join(
                page.extract_text() or "" for page in pdf.pages[:pages_to_read]
            ).strip()
        if text:
            return {
                "text": text,
                "n_pages": page_count,
                "n_chars": len(text),
                "parser": "pdfplumber",
                "status": "ok",
            }
    except Exception as error:
        log.info(
            "pdfplumber extraction failed; trying PyMuPDF",
            extra={"ctx": {"path": str(path), "error": str(error)}},
        )

    try:
        document = pymupdf.open(str(path))
        if document.needs_pass:
            document.close()
            return {
                "text": "",
                "n_pages": page_count,
                "n_chars": 0,
                "parser": None,
                "status": "encrypted",
            }
        text = "\n".join(page.get_text() for page in document[:pages_to_read]).strip()
        document.close()
    except Exception as error:
        log.warning(
            "Both PDF parsers failed", extra={"ctx": {"path": str(path), "error": str(error)}}
        )
        return {
            "text": "",
            "n_pages": page_count,
            "n_chars": 0,
            "parser": None,
            "status": "corrupt",
        }
    return {
        "text": text,
        "n_pages": page_count,
        "n_chars": len(text),
        "parser": "pymupdf" if text else None,
        "status": "ok" if text else "no_text",
    }


def _publication_day(value: object) -> date:
    timestamp = pd.Timestamp(value)
    if timestamp.tzinfo is None:
        timestamp = timestamp.tz_localize(_IST)
    else:
        timestamp = timestamp.tz_convert(_IST)
    return cast(date, timestamp.date())


def _normalized_scope_value(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return re.sub(r"\s+", " ", str(value).strip()).casefold()


def _in_pdf_scope(row: Mapping[str, Any], cfg: TremorConfig) -> bool:
    category = _normalized_scope_value(row.get("category"))
    subcategory = _normalized_scope_value(row.get("subcategory"))
    included = {_normalized_scope_value(value) for value in cfg.pdf.include_categories}
    excluded = {_normalized_scope_value(value) for value in cfg.pdf.exclude_categories}
    selected = not included or category in included
    return selected and category not in excluded and subcategory not in excluded


PDFTier = Literal["1a", "1b", "2", "all"]


def pdf_tier(row: Mapping[str, Any], cfg: TremorConfig) -> Literal["1a", "1b", "2"] | None:
    """Classify by normalized exchange labels after applying the configured PDF scope."""
    if not _in_pdf_scope(row, cfg):
        return None
    labels = {_normalized_scope_value(row.get(field)) for field in ("category", "subcategory")}
    if labels & {_normalized_scope_value(label) for label in cfg.pdf.tier1a_categories}:
        return "1a"
    if labels & {_normalized_scope_value(label) for label in cfg.pdf.tier1b_categories}:
        return "1b"
    return "2"


def _retained_sample_ids(frame: pd.DataFrame, cfg: TremorConfig) -> set[str]:
    if cfg.pdf.keep_sample_n == 0:
        return set()
    candidates = sorted(
        str(row["ann_id"])
        for row in frame.to_dict("records")
        if _in_pdf_scope(row, cfg)
        and row.get("attachment_name") is not None
        and not pd.isna(row.get("attachment_name"))
        and str(row["attachment_name"]).strip()
    )
    rng = random.Random(cfg.project.seed)
    return set(rng.sample(candidates, min(cfg.pdf.keep_sample_n, len(candidates))))


def _remove_cached_raw_pdf(
    cfg: TremorConfig,
    row: Mapping[str, Any],
    manifest: pd.DataFrame,
) -> None:
    attachment = row.get("attachment_name")
    if attachment is None or pd.isna(attachment) or not str(attachment).strip():
        return
    destination = _raw_path(
        cfg,
        _safe_attachment_name(attachment),
        _publication_day(row["dissemination_time_ist"]),
    )
    saved = manifest.loc[
        (manifest["ann_id"].astype(str) == str(row["ann_id"])) & manifest["sha256"].notna()
    ]
    for digest in saved["sha256"].astype(str):
        cached = _find_raw_pdf(destination, digest)
        if cached is not None:
            cached.unlink(missing_ok=True)


def collect_announcement_pdfs(
    cfg: TremorConfig,
    announcements: pd.DataFrame | None = None,
    *,
    start: date | None = None,
    end: date | None = None,
    tier: PDFTier = "all",
    getter: PDFGetter | None = None,
    persist_universe: bool = True,
) -> PDFCollectionResult:
    """Fetch and extract attachments for the configured in-universe announcement set."""
    all_eligible = (
        build_in_universe_announcements(cfg, announcements=announcements)
        if persist_universe
        else build_in_universe_announcements(cfg, announcements=announcements, persist=False)
    )
    eligible = all_eligible.copy()
    dissemination = pd.to_datetime(eligible["dissemination_time_ist"], errors="raise").dt.date
    if start is not None:
        eligible = eligible.loc[dissemination >= start].copy()
        dissemination = dissemination.loc[eligible.index]
    if end is not None:
        eligible = eligible.loc[dissemination <= end].copy()
    sample_ids = _retained_sample_ids(all_eligible, cfg)
    manifest_path = _manifest_path(cfg)
    manifest = _read_parquet(manifest_path, MANIFEST_COLUMNS)
    text_path = _text_path(cfg)
    text_table = _read_text_table(cfg)
    http_get = getter or _requests_get
    run_day = _aware_now().date()

    classified = [(row, pdf_tier(row, cfg)) for row in eligible.to_dict("records")]
    excluded_rows = [row for row, row_tier in classified if row_tier is None]
    if excluded_rows:
        excluded_ids = {str(row["ann_id"]) for row in excluded_rows}
        text_table = text_table.loc[~text_table["ann_id"].astype(str).isin(excluded_ids)].copy()
        _atomic_parquet(text_table[TEXT_COLUMNS], text_path)
        for row in excluded_rows:
            ann_id = str(row["ann_id"])
            latest = manifest.loc[manifest["ann_id"].astype(str) == ann_id]
            latest_status = str(latest.iloc[-1]["status"]) if not latest.empty else None
            if latest_status != "skipped_by_scope":
                manifest = _append_manifest(
                    cfg,
                    [
                        _manifest_row(
                            ann_id,
                            None,
                            http_status=None,
                            content_type=None,
                            byte_count=0,
                            digest=None,
                            status="skipped_by_scope",
                        )
                    ],
                )
            if not cfg.pdf.keep_pdfs:
                _remove_cached_raw_pdf(cfg, row, manifest)

    in_scope_rows = [
        row
        for row, row_tier in classified
        if row_tier is not None and (tier == "all" or tier == row_tier)
    ]
    for row in in_scope_rows:
        check_cancelled()
        ann_id = str(row["ann_id"])
        attachment = row.get("attachment_name")
        url_value = row.get("pdf_url")
        existing_text = text_table.loc[text_table["ann_id"].astype(str) == ann_id]
        if attachment is None or pd.isna(attachment) or not str(attachment).strip():
            no_attachment = manifest.loc[
                (manifest["ann_id"].astype(str) == ann_id) & manifest["status"].eq("no_attachment")
            ]
            if no_attachment.empty:
                manifest = _append_manifest(
                    cfg,
                    [
                        _manifest_row(
                            ann_id,
                            None,
                            http_status=None,
                            content_type=None,
                            byte_count=0,
                            digest=None,
                            status="no_attachment",
                        )
                    ],
                )
            continue
        if url_value is None or pd.isna(url_value) or not str(url_value).strip():
            raise ValueError(f"Announcement {ann_id} has an attachment but no observed pdf_url")

        parsed_url = urlparse(str(url_value))
        if parsed_url.hostname not in {"bseindia.com", "www.bseindia.com"}:
            raise ValueError(f"Unexpected attachment URL host for announcement {ann_id}")
        if "/xml-data/corpfiling/AttachLive/" not in parsed_url.path:
            raise ValueError(f"Unexpected attachment URL path for announcement {ann_id}")

        attachment_name = _safe_attachment_name(attachment)
        publication_day = _publication_day(row["dissemination_time_ist"])
        destination = _raw_path(cfg, attachment_name, publication_day)
        successful_records = manifest.loc[
            (manifest["ann_id"].astype(str) == ann_id)
            & manifest["sha256"].notna()
            & manifest["status"].isin(["ok", "corrupt"])
        ]
        known_digest = (
            str(successful_records.iloc[-1]["sha256"])
            if not successful_records.empty and pd.notna(successful_records.iloc[-1]["sha256"])
            else None
        )
        retain_pdf = cfg.pdf.keep_pdfs or ann_id in sample_ids
        if not existing_text.empty and known_digest is not None:
            saved_text = existing_text.iloc[-1]
            if str(saved_text["sha256"]) == known_digest:
                cached_pdf = _find_raw_pdf(destination, known_digest)
                if cached_pdf is not None:
                    if saved_text["status"] == "ok" and not retain_pdf:
                        cached_pdf.unlink(missing_ok=True)
                    continue
                if not retain_pdf:
                    continue

        digest: str | None = None
        pdf_path: Path | None = None
        if known_digest is not None:
            pdf_path = _find_raw_pdf(destination, known_digest)
            if pdf_path is not None:
                digest = known_digest
        elif destination.is_file():
            local_bytes = destination.read_bytes()
            if local_bytes.startswith(b"%PDF-"):
                digest = hashlib.sha256(local_bytes).hexdigest()
                pdf_path = destination
                manifest = _append_manifest(
                    cfg,
                    [
                        _manifest_row(
                            ann_id,
                            str(url_value),
                            http_status=None,
                            content_type="application/pdf",
                            byte_count=len(local_bytes),
                            digest=digest,
                            status="ok",
                            fetched_at=datetime.fromtimestamp(destination.stat().st_mtime, tz=_IST),
                        )
                    ],
                )
        if pdf_path is None:
            pdf_path, digest, attempts = _download_pdf(
                cfg,
                ann_id,
                str(url_value),
                destination,
                http_get,
                archive_first=(run_day - publication_day).days
                > cfg.pdf.archive_first_older_than_days,
            )
            manifest = _append_manifest(cfg, attempts)

        if pdf_path is None or digest is None:
            last_attempt = manifest.loc[manifest["ann_id"].astype(str) == ann_id]
            status = (
                str(last_attempt.iloc[-1]["status"]) if not last_attempt.empty else "http_error"
            )
            text_record = {
                "ann_id": ann_id,
                "text": "",
                "n_pages": 0,
                "n_chars": 0,
                "parser": None,
                "status": status,
                "sha256": None,
                "extracted_at": _aware_now(),
            }
            text_table = _upsert_text(cfg, text_record)
            continue

        extraction = _extract_text(pdf_path, cfg)
        if extraction["status"] == "corrupt":
            matching = manifest.index[
                (manifest["ann_id"].astype(str) == ann_id) & manifest["sha256"].eq(digest)
            ]
            if len(matching):
                manifest.loc[matching[-1], "status"] = "corrupt"
                _atomic_parquet(manifest[MANIFEST_COLUMNS], manifest_path)
        text_record = {
            "ann_id": ann_id,
            **extraction,
            "sha256": digest,
            "extracted_at": _aware_now(),
        }
        text_table = _upsert_text(cfg, text_record)
        if extraction["status"] == "ok" and not retain_pdf:
            pdf_path.unlink(missing_ok=True)

    manifest = _read_parquet(manifest_path, MANIFEST_COLUMNS)
    text_table = _read_parquet(text_path, TEXT_COLUMNS)
    log.info(
        "BSE announcement PDF run completed",
        extra={
            "ctx": {
                "in_universe_announcements": len(eligible),
                "manifest_attempts": len(manifest),
                "extracted_rows": len(text_table),
                "keep_pdfs": cfg.pdf.keep_pdfs,
                "kept_sample_pdfs": len(sample_ids),
                "skipped_by_scope": len(excluded_rows),
            }
        },
    )
    return PDFCollectionResult(len(eligible), manifest, text_table)
