"""Ablations (no text, no market cap, ...) and error slices (sector, size, type).

Phase: 6 | Requirements: F10, F12
Contract (docs/architecture/data-contracts.md):
    In:   feature groups, folds
    Out:  reports/ablations.csv, reports/error_slices.csv
    Rule: Ablations reuse the exact same folds as the full model.
"""

from __future__ import annotations

import pandas as pd

from tremor.core.logging import get_logger

log = get_logger(__name__)


def run_ablations(feature_groups: dict[str, list[str]]) -> pd.DataFrame:
    raise NotImplementedError("Phase 6")


def error_slices(predictions: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    raise NotImplementedError("Phase 6")
