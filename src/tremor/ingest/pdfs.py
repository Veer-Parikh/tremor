"""PDF downloader and text extractor.

Phase: 1 | Requirements: F2, N3
Contract (docs/architecture/data-contracts.md):
    In:   PDF URLs from `announcements`
    Out:  raw/pdfs/<id>.pdf and interim/announcement_text.parquet: id, text, parse_status
    Rule: Fall back to the headline when extraction fails; never re-download a cached file.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import pandas as pd

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger

log = get_logger(__name__)


class ParseStatus(StrEnum):
    OK = "ok"
    EMPTY = "empty"
    FAILED = "failed"  # text := headline
    NO_PDF = "no_pdf"  # text := headline


def download_pdfs(cfg: TremorConfig, announcements: pd.DataFrame) -> list[Path]:
    raise NotImplementedError("Phase 1")


def extract_text(cfg: TremorConfig, announcements: pd.DataFrame) -> pd.DataFrame:
    """Return id, text, parse_status. Must never drop a row."""
    raise NotImplementedError("Phase 1")
