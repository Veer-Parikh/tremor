"""Gradient boosting from scratch (log-loss, shallow trees).

Phase: 5 | Requirements: F8
Contract (docs/architecture/data-contracts.md):
    In:   X, y
    Out:  probabilities
    Rule: Training loss must fall every round (tested).
"""

from __future__ import annotations

from typing import Self

import numpy as np

from tremor.core.logging import get_logger
from tremor.models.base import ArrayF

log = get_logger(__name__)


class ScratchGBM:
    name = "gbm_scratch"

    def __init__(self, n_rounds: int = 100, learning_rate: float = 0.1, max_depth: int = 3) -> None:
        self.n_rounds = n_rounds
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.train_loss_: list[float] = []

    def fit(self, X: ArrayF, y: np.ndarray) -> Self:
        raise NotImplementedError("Phase 5")

    def predict_proba(self, X: ArrayF) -> ArrayF:
        raise NotImplementedError("Phase 5")
