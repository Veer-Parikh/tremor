"""XGBoost and LightGBM wrappers behind the shared interface.

Phase: 5 | Requirements: F8, F9
Contract (docs/architecture/data-contracts.md):
    In:   X, y
    Out:  probabilities
    Rule: Class imbalance via weights; hyperparameters tuned inside training folds only.
"""

from __future__ import annotations

from typing import Any, Self

import numpy as np

from tremor.core.logging import get_logger
from tremor.models.base import ArrayF

log = get_logger(__name__)


class XGBModel:
    name = "xgboost"

    def __init__(self, **params: Any) -> None:
        self.params = params

    def fit(self, X: ArrayF, y: np.ndarray) -> Self:
        raise NotImplementedError("Phase 5")

    def predict_proba(self, X: ArrayF) -> ArrayF:
        raise NotImplementedError("Phase 5")


class LGBMModel:
    name = "lightgbm"

    def __init__(self, **params: Any) -> None:
        self.params = params

    def fit(self, X: ArrayF, y: np.ndarray) -> Self:
        raise NotImplementedError("Phase 5")

    def predict_proba(self, X: ArrayF) -> ArrayF:
        raise NotImplementedError("Phase 5")
