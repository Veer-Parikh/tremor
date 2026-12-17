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
    if (
        set(TEXT_COLUMNS).issubset(frame.columns)
        and not frame[["cid_ratio", "n_alpha_chars", "body_text"]].isna().any().any()
    ):
        upgraded = frame[TEXT_COLUMNS].assign(
            readable=frame["cid_ratio"].le(cfg.pdf.cid_ratio_threshold)
            & frame["n_alpha_chars"].ge(cfg.pdf.min_alpha_chars)
        )
    else:
        upgraded = _enrich_text_frame(frame, cfg)
    if not frame.equals(upgraded):
        _atomic_parquet(upgraded, path)
    return upgraded


def _enrich_text_frame(frame: pd.DataFrame, cfg: TremorConfig) -> pd.DataFrame:
    if frame.empty:
        return pd.DataFrame(columns=TEXT_COLUMNS)
    records = [_complete_text_record(row, cfg) for row in frame.to_dict("records")]
    return pd.DataFrame.from_records(records, columns=TEXT_COLUMNS)


class _PDFCheckpoint:
    """Index existing artifacts once and write bounded batches before deleting temporary PDFs."""

    def __init__(self, cfg: TremorConfig) -> None:
        self.cfg = cfg
        self.attempts: list[dict[str, Any]] = _read_parquet(
            _manifest_path(cfg), MANIFEST_COLUMNS
        ).to_dict("records")
        self.text: dict[str, dict[str, Any]] = {
            str(row["ann_id"]): row for row in _read_text_table(cfg).to_dict("records")
        }
        self.latest: dict[str, dict[str, Any]] = {}
        self.usable: dict[str, str] = {}
        self.digests: dict[str, dict[str, dict[str, Any]]] = {}
        self.no_attachment: set[str] = set()
        self.pending_attempts = 0
        self.pending_text = 0
        self.cleanup: set[Path] = set()
        self.retained: set[Path] = set()
        for row in self.attempts:
            self._index_attempt(row)

    def _index_attempt(self, row: dict[str, Any]) -> None:
        ann_id = str(row["ann_id"])
        self.latest[ann_id] = row
        if row["status"] == "no_attachment":
            self.no_attachment.add(ann_id)
        if pd.notna(row["sha256"]):
            digest = str(row["sha256"])
            self.digests.setdefault(ann_id, {})[digest] = row
            if row["status"] in {"ok", "corrupt"}:
                self.usable[ann_id] = digest

    def add_attempts(self, rows: list[dict[str, Any]]) -> None:
        self.attempts.extend(rows)
        self.pending_attempts += len(rows)
        for row in rows:
            self._index_attempt(row)

    def mark_corrupt(self, ann_id: str, digest: str) -> None:
        row = self.digests.get(ann_id, {}).get(digest)
        if row is not None and row["status"] != "corrupt":
            row["status"] = "corrupt"
            self.pending_attempts += 1

    def remove_text(self, ann_id: str) -> None:
        if self.text.pop(ann_id, None) is not None:
            self.pending_text += 1

    def add_text(self, row: dict[str, Any]) -> None:
        ann_id = str(row["ann_id"])
        self.text.pop(ann_id, None)
        self.text[ann_id] = _complete_text_record(row, self.cfg)
        self.pending_text += 1

    def retain_or_release(self, path: Path, *, retain: bool) -> None:
        if retain:
            self.retained.add(path)
            self.cleanup.discard(path)
        elif path not in self.retained:
            self.cleanup.add(path)

    def manifest_frame(self) -> pd.DataFrame:
        return pd.DataFrame.from_records(self.attempts, columns=MANIFEST_COLUMNS)

    def text_frame(self) -> pd.DataFrame:
        return pd.DataFrame.from_records(list(self.text.values()), columns=TEXT_COLUMNS)

    def flush_if_full(self) -> None:
        if max(self.pending_attempts, self.pending_text) >= self.cfg.data.batch_size:
            self.flush()

    def flush(self) -> None:
        if self.pending_attempts:
            _atomic_parquet(self.manifest_frame(), _manifest_path(self.cfg))
            self.pending_attempts = 0
        if self.pending_text:
            _atomic_parquet(self.text_frame(), _text_path(self.cfg))
            self.pending_text = 0
        while self.cleanup:
            path = next(iter(self.cleanup))
            path.unlink(missing_ok=True)
            self.cleanup.remove(path)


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


def _collect_pdf_row(
    cfg: TremorConfig,
    row: Mapping[str, Any],
    checkpoint: _PDFCheckpoint,
    sample_ids: set[str],
    http_get: PDFGetter,
    run_day: date,
) -> None:
    ann_id = str(row["ann_id"])
    attachment = row.get("attachment_name")
    url_value = row.get("pdf_url")
    if attachment is None or pd.isna(attachment) or not str(attachment).strip():
        if ann_id not in checkpoint.no_attachment:
            checkpoint.add_attempts(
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
                ]
            )
        return
    if url_value is None or pd.isna(url_value) or not str(url_value).strip():
        raise ValueError(f"Announcement {ann_id} has an attachment but no observed pdf_url")

    parsed_url = urlparse(str(url_value))
    if parsed_url.hostname not in {"bseindia.com", "www.bseindia.com"}:
        raise ValueError(f"Unexpected attachment URL host for announcement {ann_id}")
    if "/xml-data/corpfiling/AttachLive/" not in parsed_url.path:
        raise ValueError(f"Unexpected attachment URL path for announcement {ann_id}")

    publication_day = _publication_day(row["dissemination_time_ist"])
    destination = _raw_path(cfg, _safe_attachment_name(attachment), publication_day)
    known_digest = checkpoint.usable.get(ann_id)
    saved_text = checkpoint.text.get(ann_id, {})
    retain_pdf = cfg.pdf.keep_pdfs or ann_id in sample_ids
    cached_pdf = _find_raw_pdf(destination, known_digest) if known_digest is not None else None
    if known_digest is not None and str(saved_text.get("sha256")) == known_digest:
        if cached_pdf is not None:
            if saved_text["status"] == "ok" or retain_pdf:
                checkpoint.retain_or_release(cached_pdf, retain=retain_pdf)
            return
        if not retain_pdf:
            return

    pdf_path = cached_pdf
    digest = known_digest if pdf_path is not None else None
    if known_digest is None and destination.is_file():
        local_bytes = destination.read_bytes()
        if local_bytes.startswith(b"%PDF-"):
            digest = hashlib.sha256(local_bytes).hexdigest()
            pdf_path = destination
            checkpoint.add_attempts(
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
                ]
            )
    if pdf_path is None:
        pdf_path, digest, attempts = _download_pdf(
            cfg,
            ann_id,
            str(url_value),
            destination,
            http_get,
            archive_first=(run_day - publication_day).days > cfg.pdf.archive_first_older_than_days,
        )
        checkpoint.add_attempts(attempts)

    if pdf_path is None or digest is None:
        extraction = {
            "text": "",
            "n_pages": 0,
            "n_chars": 0,
            "parser": None,
            "status": checkpoint.latest.get(ann_id, {}).get("status", "http_error"),
        }
    else:
        extraction = _extract_text(pdf_path, cfg)
        if extraction["status"] == "corrupt":
            checkpoint.mark_corrupt(ann_id, digest)
        if extraction["status"] == "ok" or retain_pdf:
            checkpoint.retain_or_release(pdf_path, retain=retain_pdf)
    checkpoint.add_text(
        {"ann_id": ann_id, **extraction, "sha256": digest, "extracted_at": _aware_now()}
    )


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
    checkpoint = _PDFCheckpoint(cfg)
    http_get = getter or _requests_get
    run_day = _aware_now().date()

    classified = [(row, pdf_tier(row, cfg)) for row in eligible.to_dict("records")]
    excluded_rows = [row for row, row_tier in classified if row_tier is None]
    try:
        for row in excluded_rows:
            check_cancelled()
            ann_id = str(row["ann_id"])
            checkpoint.remove_text(ann_id)
            if checkpoint.latest.get(ann_id, {}).get("status") != "skipped_by_scope":
                checkpoint.add_attempts(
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
                    ]
                )
            attachment = row.get("attachment_name")
            digests = checkpoint.digests.get(ann_id, {})
            if (
                not cfg.pdf.keep_pdfs
                and digests
                and pd.notna(attachment)
                and str(attachment).strip()
            ):
                destination = _raw_path(
                    cfg,
                    _safe_attachment_name(attachment),
                    _publication_day(row["dissemination_time_ist"]),
                )
                for digest in digests:
                    if cached := _find_raw_pdf(destination, digest):
                        checkpoint.retain_or_release(cached, retain=False)
            checkpoint.flush_if_full()
        for row, row_tier in classified:
            if row_tier is not None and (tier == "all" or tier == row_tier):
                check_cancelled()
                _collect_pdf_row(cfg, row, checkpoint, sample_ids, http_get, run_day)
                checkpoint.flush_if_full()
    finally:
        checkpoint.flush()

    manifest = checkpoint.manifest_frame()
    text_table = checkpoint.text_frame()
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
