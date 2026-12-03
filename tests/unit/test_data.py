"""Data-layer tests (Phases 1-2): schemas, uniqueness, prices, alignment, labels."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from tremor.core.config import TremorConfig
from tremor.ingest.announcements import ANNOUNCEMENT_COLUMNS, run_announcements

PHASE1 = pytest.mark.skip(reason="Phase 1: implement with tremor.ingest")
PHASE2 = pytest.mark.skip(reason="Phase 2: implement with tremor.prep")
FIXTURE = Path(__file__).parents[1] / "fixtures" / "bse_announcements_two_pages.json"
TRADING_DAY = date(2026, 11, 27)


class _FixtureBSE:
    def __init__(self, pages: list[dict[str, Any]]) -> None:
        self.pages = pages

    def __enter__(self) -> _FixtureBSE:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def announcements(self, page_no: int = 1, **_: object) -> dict[str, Any]:
        return self.pages[page_no - 1]


def _run_fixture_backfill(cfg: TremorConfig) -> Any:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    data = cfg.data.model_copy(
        update={
            "start_date": TRADING_DAY,
            "end_date": TRADING_DAY,
            "request_delay_seconds": 0.0,
            "max_retries": 0,
        }
    )
    policy = cfg.backfill.model_copy(update={"announcement_page_size": 2})
    run_cfg = cfg.model_copy(update={"data": data, "backfill": policy})
    return run_announcements(
        run_cfg,
        mode="backfill",
        today=TRADING_DAY,
        client_factory=lambda **_: _FixtureBSE(fixture["pages"]),
    )


def test_announcement_schema_and_unique_ids(cfg) -> None:  # type: ignore[no-untyped-def]
    _run_fixture_backfill(cfg)
    partition = Path(cfg.paths.data_interim) / "announcements" / "month=2026-11" / "part.parquet"
    frame = pd.read_parquet(partition)
    assert list(frame.columns) == ANNOUNCEMENT_COLUMNS
    assert frame["ann_id"].is_unique


def test_no_negative_prices_and_known_split_adjusted() -> None: ...


def test_collector_rerun_fetches_nothing_new(cfg) -> None:  # type: ignore[no-untyped-def]
    """N3: idempotent collectors."""
    first = _run_fixture_backfill(cfg)
    second = _run_fixture_backfill(cfg)
    assert first.new_rows_stored == 3
    assert second.new_rows_stored == 0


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
