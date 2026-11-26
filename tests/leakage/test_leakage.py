"""Leakage guards (N1). The most important tests in the repo: a leaky pipeline produces
impressive numbers that mean nothing, and ordinary unit tests will not catch it."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.leakage
PHASE3 = pytest.mark.skip(reason="Phase 3: implement with walkforward + structured features")


@PHASE3
def test_every_train_date_precedes_every_test_date() -> None: ...


@PHASE3
def test_purge_and_embargo_gap_respected() -> None: ...


@PHASE3
def test_features_unchanged_when_future_prices_deleted() -> None:
    """Delete all price rows after t0; the feature matrix must be identical."""


@PHASE3
def test_canary_feature_trips_the_leakage_test() -> None:
    """A feature built from the 5-day return MUST make the test above fail."""


@pytest.mark.skip(reason="Phase 4: TF-IDF vocabulary fitted on training folds only")
def test_tfidf_fit_on_train_only() -> None: ...
