"""Abnormal returns and binary labels.

Phase: 2 | Requirements: F6
Contract (docs/architecture/data-contracts.md):
    In:   events, prices_adj, benchmark
    Out:  ar_1d, ar_5d, label_1d, label_5d (+ class-balance report)
    Rule: Return base is the close BEFORE t0. Only labels may look forward in time.
"""

from __future__ import annotations

import pandas as pd

from tremor.core.logging import get_logger

log = get_logger(__name__)


def abnormal_return(
    stock_close: pd.Series, bench_close: pd.Series, t0: pd.Timestamp, horizon: int
) -> float:
    """(stock[t0+h-1] / stock[t0-1] - 1) - (bench[t0+h-1] / bench[t0-1] - 1)."""
    raise NotImplementedError("Phase 2")


def build_labels(
    events: pd.DataFrame,
    prices: pd.DataFrame,
    bench: pd.DataFrame,
    horizons: list[int],
    threshold: float,
) -> pd.DataFrame:
    raise NotImplementedError("Phase 2")
