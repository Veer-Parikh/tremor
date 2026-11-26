"""Decision tree from scratch (Gini or entropy, recursive splitting).

Phase: 5 | Requirements: F8
Contract (docs/architecture/data-contracts.md):
    In:   X, y
    Out:  probabilities
    Rule: Must match scikit-learn accuracy on a toy dataset (tests/unit/test_models.py).
"""

from __future__ import annotations

from typing import Literal, Self

import numpy as np

from tremor.core.logging import get_logger
from tremor.models.base import ArrayF

log = get_logger(__name__)


class ScratchTree:
    name = "tree_scratch"

    def __init__(
        self,
        max_depth: int = 5,
        min_samples_leaf: int = 20,
        criterion: Literal["gini", "entropy"] = "gini",
    ) -> None:
        self.max_depth = max_depth
        self.min_samples_leaf = min_samples_leaf
        self.criterion = criterion

    def fit(self, X: ArrayF, y: np.ndarray) -> Self:
        raise NotImplementedError("Phase 5")

    def predict_proba(self, X: ArrayF) -> ArrayF:
        raise NotImplementedError("Phase 5")
