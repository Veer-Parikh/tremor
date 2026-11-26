"""Company master: identifiers, sector and shares outstanding as of each date.

Phase: 1 | Requirements: F4, N4
Contract (docs/architecture/data-contracts.md):
    In:   symbols
    Out:  raw/company_master.parquet: scrip_code, nse_symbol, ticker, sector, shares_out, valid_from, valid_to
    Rule: Point-in-time: market cap = close x shares as of the announcement date.
"""

from __future__ import annotations

import pandas as pd

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger

log = get_logger(__name__)


def build_company_master(cfg: TremorConfig, symbols: list[str]) -> pd.DataFrame:
    raise NotImplementedError("Phase 1")


def shares_as_of(master: pd.DataFrame, ticker: str, on: pd.Timestamp) -> float:
    """Shares outstanding known on `on` (valid_from <= on < valid_to)."""
    raise NotImplementedError("Phase 1")
