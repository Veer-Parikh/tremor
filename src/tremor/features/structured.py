"""Point-in-time structured features.

Phase: 3 | Requirements: F7, N1, N4
Contract (docs/architecture/data-contracts.md):
    In:   events, price/master history strictly before t0
    Out:  feature matrix, one row per event (market cap, sector, order size / mcap, volume spike, volatility)
    Rule: Uses only data dated before t0. Guarded by tests/leakage/.
"""

from __future__ import annotations

import pandas as pd

from tremor.core.logging import get_logger

log = get_logger(__name__)


def build_structured_features(
    events: pd.DataFrame, prices: pd.DataFrame, master: pd.DataFrame
) -> pd.DataFrame:
    raise NotImplementedError("Phase 3")
