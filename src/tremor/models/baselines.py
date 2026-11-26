"""Majority-class and logistic regression baselines.

Phase: 2 | Requirements: F8
Contract (docs/architecture/data-contracts.md):
    In:   X, y
    Out:  probabilities
    Rule: Majority baseline is the floor every model must beat.
"""

from __future__ import annotations

from typing import Self

import numpy as np

from tremor.core.logging import get_logger
from tremor.models.base import ArrayF

log = get_logger(__name__)


class MajorityClass:
    """Predicts the training positive rate for every row. Implemented: it is trivial and used by tests."""

    name = "majority"

    def __init__(self) -> None:
        self.p_: float | None = None

    def fit(self, X: ArrayF, y: np.ndarray) -> Self:
        self.p_ = float(np.mean(y))
        log.debug("majority fitted", extra={"ctx": {"positive_rate": self.p_}})
        return self

    def predict_proba(self, X: ArrayF) -> ArrayF:
        if self.p_ is None:
            raise RuntimeError("fit() before predict_proba()")
        return np.full(len(X), self.p_, dtype=np.float64)


class LogisticBaseline:
    name = "logistic"

    def fit(self, X: ArrayF, y: np.ndarray) -> Self:
        raise NotImplementedError("Phase 3")

    def predict_proba(self, X: ArrayF) -> ArrayF:
        raise NotImplementedError("Phase 3")
