"""Expanding-window walk-forward splitter with purge and embargo.

Phase: 3 | Requirements: F9, N1
Contract (docs/architecture/data-contracts.md):
    In:   dataset with event dates (t0)
    Out:  list of (train_idx, test_idx) pairs
    Rule: Every train date precedes every test date, separated by purge + embargo days.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from tremor.core.logging import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class Fold:
    number: int
    train_idx: np.ndarray
    test_idx: np.ndarray


def walk_forward_splits(
    dates: pd.Series, n_folds: int, min_train_days: int, purge_days: int, embargo_days: int
) -> list[Fold]:
    raise NotImplementedError("Phase 3: invariants tested in tests/leakage/test_leakage.py")
