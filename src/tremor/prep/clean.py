"""Cleaning and deduplication of the raw zone.

Phase: 2 | Requirements: F5, N2
Contract (docs/architecture/data-contracts.md):
    In:   raw zone tables
    Out:  interim/announcements_clean.parquet
    Rule: Never mutate raw files; every dropped row is counted and logged with a reason.
"""

from __future__ import annotations

import pandas as pd

from tremor.core.logging import get_logger

log = get_logger(__name__)


def clean_announcements(raw: pd.DataFrame) -> pd.DataFrame:
    raise NotImplementedError("Phase 2")
