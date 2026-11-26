"""Probability-cutoff backtest with fixed holding period.

Phase: 6 | Requirements: F11
Contract (docs/architecture/data-contracts.md):
    In:   calibrated probabilities, prices
    Out:  trade log, equity curve, net return
    Rule: Enter at the open of t0 (or the configured rule), hold N days, costs always applied.
"""

from __future__ import annotations

import pandas as pd

from tremor.core.config import BacktestCfg
from tremor.core.logging import get_logger

log = get_logger(__name__)


def run_backtest(
    scored_events: pd.DataFrame, prices: pd.DataFrame, cfg: BacktestCfg
) -> tuple[pd.DataFrame, pd.Series]:
    """Return (trade_log, equity_curve)."""
    raise NotImplementedError("Phase 6")
