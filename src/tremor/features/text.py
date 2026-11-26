"""Text features: TF-IDF first, cached sentence embeddings second, category encodings.

Phase: 4 | Requirements: F7, N1, N5
Contract (docs/architecture/data-contracts.md):
    In:   headline + PDF text
    Out:  sparse TF-IDF matrix / dense embeddings keyed by event id
    Rule: TF-IDF vocabulary is fitted on training folds only; embedding cache is deterministic.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from tremor.core.logging import get_logger

log = get_logger(__name__)


class FoldTfidf:
    """Wraps a vectorizer so it can only be fit on a training fold."""

    def fit(self, train_text: pd.Series) -> FoldTfidf:
        raise NotImplementedError("Phase 4")

    def transform(self, text: pd.Series) -> object:
        raise NotImplementedError("Phase 4")


def cached_embeddings(text: pd.Series, model_name: str, cache_dir: Path) -> pd.DataFrame:
    raise NotImplementedError("Phase 4")
