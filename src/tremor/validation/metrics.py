"""Evaluation metrics: PR-AUC, precision@k, Brier.

Phase: 3 | Requirements: F9, N8
Contract (docs/architecture/data-contracts.md):
    In:   y_true, y_prob
    Out:  metric dict
    Rule: Same folds and same metric code for every model.
"""

from __future__ import annotations

import numpy as np

from tremor.core.logging import get_logger

log = get_logger(__name__)


def brier_score(y_true: np.ndarray, y_prob: np.ndarray) -> float:
    """Mean squared error of probabilities. Implemented now: needed by calibration tests."""
    y_true = np.asarray(y_true, dtype=float)
    y_prob = np.asarray(y_prob, dtype=float)
    if y_true.shape != y_prob.shape:
        raise ValueError("shape mismatch")
    return float(np.mean((y_prob - y_true) ** 2))


def precision_at_k(y_true: np.ndarray, y_prob: np.ndarray, k: int) -> float:
    raise NotImplementedError("Phase 3")


def pr_auc(y_true: np.ndarray, y_prob: np.ndarray) -> float:
    raise NotImplementedError("Phase 3")
