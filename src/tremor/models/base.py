"""Shared model interface. Every model in this package implements it.

Phase: 3 | Requirements: F8
Contract (docs/architecture/data-contracts.md):
    In:   features X, labels y
    Out:  predicted probability of the positive class per row
    Rule: One shared fit / predict_proba interface so every model runs through the same folds.
"""

from __future__ import annotations

from typing import Protocol, Self, runtime_checkable

import numpy as np
import numpy.typing as npt

from tremor.core.logging import get_logger

log = get_logger(__name__)

ArrayF = npt.NDArray[np.float64]


@runtime_checkable
class ProbabilisticClassifier(Protocol):
    name: str

    def fit(self, X: ArrayF, y: npt.NDArray[np.int_]) -> Self: ...

    def predict_proba(self, X: ArrayF) -> ArrayF:
        """Return shape (n,) probability of label == 1."""
        ...
