"""Probability calibration (Platt / isotonic) and reliability curves.

Phase: 6 | Requirements: F10
Contract (docs/architecture/data-contracts.md):
    In:   out-of-fold probabilities
    Out:  calibrated probabilities, reliability curve
    Rule: Calibrator is fitted on training folds only.
"""

from __future__ import annotations

from typing import Literal

import numpy as np

from tremor.core.logging import get_logger

log = get_logger(__name__)


def fit_calibrator(
    y_prob_train: np.ndarray, y_train: np.ndarray, method: Literal["platt", "isotonic"] = "isotonic"
) -> object:
    raise NotImplementedError("Phase 6")


def reliability_curve(
    y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 10
) -> tuple[np.ndarray, np.ndarray]:
    raise NotImplementedError("Phase 6")
