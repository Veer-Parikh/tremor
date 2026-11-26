"""BSE (NSE optional) announcement collector.

Phase: 1 | Requirements: F1, N3, N7
Contract (docs/architecture/data-contracts.md):
    In:   date range, exchange
    Out:  raw/announcements.parquet: id, scrip_code, symbol, ts_ist, category, headline, pdf_url
    Rule: Dedupe on the exchange announcement id; cached + resumable; polite delays.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger

log = get_logger(__name__)

ANNOUNCEMENT_COLUMNS = ["id", "scrip_code", "symbol", "ts_ist", "category", "headline", "pdf_url"]


def collect_announcements(
    cfg: TremorConfig, start: date, end: date, exchange: str = "BSE"
) -> pd.DataFrame:
    """Fetch announcements for [start, end]. Skip any day already cached in the raw zone."""
    raise NotImplementedError("Phase 1: see docs/plans/phases/phase-1-data-gathering.md")
