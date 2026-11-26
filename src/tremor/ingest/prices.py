"""Daily OHLCV collector for stocks and the benchmark.

Phase: 1 | Requirements: F3, N3
Contract (docs/architecture/data-contracts.md):
    In:   tickers, date range
    Out:  raw/prices_raw.parquet and raw/prices_adj.parquet: ticker, date, open, high, low, close, volume
    Rule: Keep both raw and split/bonus-adjusted series; adjusted is used for returns.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger

log = get_logger(__name__)

PRICE_COLUMNS = ["ticker", "date", "open", "high", "low", "close", "volume"]


def collect_prices(
    cfg: TremorConfig, tickers: list[str], start: date, end: date
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (prices_raw, prices_adj)."""
    raise NotImplementedError("Phase 1")
