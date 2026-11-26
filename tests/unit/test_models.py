"""Model correctness (Phases 2, 5). Placeholders are skipped until their phase starts;
un-skip them first and make them fail before writing the implementation (TDD)."""

from __future__ import annotations

import numpy as np
import pytest

from tremor.models.base import ProbabilisticClassifier
from tremor.models.baselines import MajorityClass


def test_majority_predicts_training_rate() -> None:
    X = np.zeros((10, 2))
    y = np.array([1, 0, 0, 0, 1, 0, 0, 0, 0, 0])
    m = MajorityClass().fit(X, y)
    assert isinstance(m, ProbabilisticClassifier)
    assert np.allclose(m.predict_proba(np.zeros((4, 2))), 0.2)


@pytest.mark.skip(reason="Phase 5: scratch tree matches sklearn accuracy on a toy dataset")
def test_scratch_tree_matches_sklearn() -> None: ...


@pytest.mark.skip(reason="Phase 5: boosting training loss falls every round")
def test_gbm_loss_decreases() -> None: ...


@pytest.mark.skip(reason="Phase 5: shuffled labels score near the majority baseline")
def test_shuffled_labels_near_baseline() -> None: ...
