"""Evaluation and backtest maths (Phase 6)."""

from __future__ import annotations

import numpy as np
import pytest

from tremor.backtest.costs import apply_round_trip_cost
from tremor.validation.metrics import brier_score


@pytest.mark.parametrize("gross", [-0.1, 0.0, 0.05, 0.3])
def test_costs_never_raise_return(gross: float) -> None:
    assert apply_round_trip_cost(gross, 15) < gross
    assert apply_round_trip_cost(gross, 0) == pytest.approx(gross)


def test_brier_perfect_and_constant() -> None:
    y = np.array([0, 1, 1, 0])
    assert brier_score(y, y.astype(float)) == 0.0
    assert brier_score(y, np.full(4, 0.5)) == pytest.approx(0.25)


@pytest.mark.skip(reason="Phase 6: perfectly calibrated synthetic data gives expected Brier")
def test_calibrated_synthetic_brier() -> None: ...


@pytest.mark.skip(
    reason="Phase 6: zero-cost backtest of 3 hand-made trades == hand-computed return"
)
def test_backtest_hand_computed() -> None: ...
