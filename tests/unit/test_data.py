"""Data-layer tests (Phases 1-2): schemas, uniqueness, prices, alignment, labels."""

from __future__ import annotations

import pytest

PHASE1 = pytest.mark.skip(reason="Phase 1: implement with tremor.ingest")
PHASE2 = pytest.mark.skip(reason="Phase 2: implement with tremor.prep")


@PHASE1
def test_announcement_schema_and_unique_ids() -> None: ...


@PHASE1
def test_no_negative_prices_and_known_split_adjusted() -> None: ...


@PHASE1
def test_collector_rerun_fetches_nothing_new() -> None:
    """N3: idempotent collectors."""


@PHASE2
@pytest.mark.parametrize(
    ("ts_ist", "expected_t0"),
    [
        ("2024-03-14 15:29", "2024-03-14"),  # before close -> same day
        ("2024-03-14 15:31", "2024-03-15"),  # after close -> next day
        ("2024-03-15 18:00", "2024-03-18"),  # Friday evening -> Monday
        ("2024-03-25 10:00", "2024-03-26"),  # market holiday (Holi) -> next trading day
    ],
)
def test_first_tradable_day(ts_ist: str, expected_t0: str) -> None: ...


@PHASE2
def test_abnormal_return_three_hand_computed_events() -> None: ...
