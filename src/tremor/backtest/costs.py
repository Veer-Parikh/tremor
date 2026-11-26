"""Transaction-cost model.

Phase: 6 | Requirements: F11
Contract (docs/architecture/data-contracts.md):
    In:   gross return, cost bps
    Out:  net return
    Rule: Costs are always on; adding costs never raises return (tested).
"""

from __future__ import annotations

from tremor.core.logging import get_logger

log = get_logger(__name__)


def apply_round_trip_cost(gross_return: float, cost_bps_per_side: float) -> float:
    """Net return after paying cost on entry and exit. Implemented: pure arithmetic."""
    if cost_bps_per_side < 0:
        raise ValueError("cost must be non-negative")
    c = cost_bps_per_side / 10_000
    return (1 + gross_return) * (1 - c) * (1 - c) - 1
