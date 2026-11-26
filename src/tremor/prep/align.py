"""Map every announcement to its first tradable day t0.

Phase: 2 | Requirements: F5, N1
Contract (docs/architecture/data-contracts.md):
    In:   clean announcements, trading calendar
    Out:  processed/events.parquet: one row per announcement with t0
    Rule: Strictly after 15:30 IST (or non-trading day) -> next trading day. 15:29 same day, 15:31 next.
"""

from __future__ import annotations

from datetime import time

import pandas as pd

from tremor.core.logging import get_logger

log = get_logger(__name__)

MARKET_CLOSE = time(15, 30)


def first_tradable_day(
    ts_ist: pd.Timestamp, trading_days: pd.DatetimeIndex, close: time = MARKET_CLOSE
) -> pd.Timestamp:
    """Return t0 for one announcement timestamp (tz-aware, Asia/Kolkata)."""
    raise NotImplementedError("Phase 2: table-driven tests in tests/unit/test_data.py")


def align_events(announcements: pd.DataFrame, trading_days: pd.DatetimeIndex) -> pd.DataFrame:
    raise NotImplementedError("Phase 2")
