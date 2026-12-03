"""Network-free tests for BSE raw-page collection, normalization, dedupe, and resume."""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from tremor.core.config import TremorConfig
from tremor.core.logging import setup_logging
from tremor.ingest.announcements import _can_mark_complete, _normalized_row, run_announcements


def test_backfill_defaults_to_config_end_and_accepts_explicit_override(cfg) -> None:
    setup_logging(level="CRITICAL", log_file=None)
    cfg = _quick_cfg(cfg)
    requested = []

    class EmptyBSE(FixtureBSE):
        def announcements(self, page_no: int = 1, **kwargs: object) -> dict[str, Any]:
            requested.append(kwargs["from_date"].date())
            return {"Table": [], "Table1": [{"ROWCNT": 0}]}

    def factory(**_: object) -> EmptyBSE:
        return EmptyBSE([], [], {})

    run_announcements(cfg, "backfill", today=date(2026, 11, 30), client_factory=factory)
    assert requested == [TRADING_DAY]
    run_announcements(
        cfg, "backfill", end=date(2026, 11, 30), today=date(2026, 12, 2), client_factory=factory
    )
    assert requested == [
        TRADING_DAY,
        date(2026, 11, 28),
        date(2026, 11, 29),
        date(2026, 11, 30),
    ]


def test_interrupt_records_unfinished_day_as_pending(cfg, monkeypatch) -> None:
    setup_logging(level="CRITICAL", log_file=None)
    cfg = _quick_cfg(cfg)

    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr("tremor.ingest.announcements._collect_day", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run_announcements(cfg, "backfill", today=TRADING_DAY)
    state = json.loads(Path(cfg.paths.announcement_state).read_text(encoding="utf-8"))
    assert state["pending_days"] == [TRADING_DAY.isoformat()]
    assert "last_completed_day" not in state


FIXTURE = Path(__file__).parents[1] / "fixtures" / "bse_announcements_two_pages.json"
TRADING_DAY = date(2026, 11, 27)


def _quick_cfg(cfg: TremorConfig) -> TremorConfig:
    data = cfg.data.model_copy(
        update={
            "start_date": TRADING_DAY,
            "end_date": TRADING_DAY,
            "request_delay_seconds": 0.0,
            "max_retries": 0,
            "retry_initial_wait_seconds": 0.0,
            "retry_jitter_seconds": 0.0,
        }
    )
    policy = cfg.backfill.model_copy(update={"announcement_page_size": 2})
    return cfg.model_copy(update={"data": data, "backfill": policy})


def _pages() -> list[dict[str, Any]]:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return fixture["pages"]


class FixtureBSE:
    def __init__(
        self,
        pages: list[dict[str, Any]],
        calls: list[int],
        failures_remaining: dict[int, int],
    ) -> None:
        self.pages = pages
        self.calls = calls
        self.failures_remaining = failures_remaining

    def __enter__(self) -> FixtureBSE:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def announcements(self, page_no: int = 1, **_: object) -> dict[str, Any]:
        self.calls.append(page_no)
        if self.failures_remaining.get(page_no, 0) > 0:
            self.failures_remaining[page_no] -= 1
            raise ConnectionError("simulated transient BSE failure")
        return self.pages[page_no - 1]


def test_two_page_backfill_normalizes_deduplicates_and_is_idempotent(cfg) -> None:  # type: ignore[no-untyped-def]
    setup_logging(level="CRITICAL", log_file=None)
    cfg = _quick_cfg(cfg)
    calls: list[int] = []

    def factory(**_: object) -> FixtureBSE:
        return FixtureBSE(_pages(), calls, {})

    first = run_announcements(
        cfg,
        mode="backfill",
        today=TRADING_DAY,
        client_factory=factory,
    )
    assert first.rows_fetched == 4
    assert first.pages == 2
    assert first.new_rows_stored == 3
    assert calls == [1, 2]

    raw_dir = Path(cfg.paths.data_raw) / "bse_announcements" / f"date={TRADING_DAY.isoformat()}"
    raw_pages = sorted(raw_dir.glob("page_*.json"))
    assert [path.name for path in raw_pages] == ["page_0001.json", "page_0002.json"]
    page_envelope = json.loads(raw_pages[0].read_text(encoding="utf-8"))
    assert page_envelope["request_params"]["page_no"] == 1
    assert page_envelope["fetched_at"].endswith("+05:30")

    partition = Path(cfg.paths.data_interim) / "announcements" / "month=2026-11" / "part.parquet"
    stored = pd.read_parquet(partition)
    assert stored["ann_id"].is_unique
    assert len(stored) == 3
    assert str(stored["dissemination_time_ist"].dt.tz) == "Asia/Kolkata"
    first_filing = stored.loc[stored["ann_id"] == "fixture-ann-1"].iloc[0]
    assert first_filing["dissemination_time_ist"].isoformat() == "2026-11-27T09:04:00+05:30"
    assert first_filing["news_time_ist"].isoformat() == "2026-11-27T09:00:00+05:30"
    assert first_filing["pdf_url"].endswith("/fixture-one.pdf")

    second = run_announcements(
        cfg,
        mode="backfill",
        today=TRADING_DAY,
        client_factory=lambda **_: (_ for _ in ()).throw(AssertionError("should be skipped")),
    )
    assert second.new_rows_stored == 0
    assert second.pages == 0
    assert second.days[0].status == "skipped"


def test_failed_day_resumes_from_saved_page(cfg) -> None:  # type: ignore[no-untyped-def]
    setup_logging(level="CRITICAL", log_file=None)
    cfg = _quick_cfg(cfg)
    calls: list[int] = []
    failures = {2: 1}

    def factory(**_: object) -> FixtureBSE:
        return FixtureBSE(_pages(), calls, failures)

    first = run_announcements(
        cfg,
        mode="backfill",
        today=TRADING_DAY,
        client_factory=factory,
    )
    assert first.days[0].status == "failed"
    state = json.loads(Path(cfg.paths.announcement_state).read_text(encoding="utf-8"))
    assert state["failed_days"][TRADING_DAY.isoformat()].startswith("ConnectionError:")
    assert (
        Path(cfg.paths.data_raw) / "bse_announcements" / f"date={TRADING_DAY}" / "page_0001.json"
    ).exists()

    calls.clear()
    resumed = run_announcements(
        cfg,
        mode="backfill",
        today=TRADING_DAY,
        client_factory=factory,
    )
    assert resumed.days[0].status == "completed"
    assert calls == [2]
    assert resumed.new_rows_stored == 3


def test_incremental_retries_watermark_overlap(cfg) -> None:  # type: ignore[no-untyped-def]
    setup_logging(level="CRITICAL", log_file=None)
    cfg = _quick_cfg(cfg)
    state_path = Path(cfg.paths.announcement_state)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "completed_days": [TRADING_DAY.isoformat()],
                "failed_days": {},
                "last_completed_day": TRADING_DAY.isoformat(),
            }
        ),
        encoding="utf-8",
    )
    queried_dates: list[date] = []

    class EmptyDayBSE(FixtureBSE):
        def announcements(self, page_no: int = 1, **kwargs: object) -> dict[str, Any]:
            request_date = kwargs["from_date"]
            queried_dates.append(request_date.date())  # type: ignore[union-attr]
            return {"Table": [], "Table1": [{"ROWCNT": 0}]}

    summary = run_announcements(
        cfg,
        mode="incremental",
        today=TRADING_DAY + pd.Timedelta(days=1),
        client_factory=lambda **_: EmptyDayBSE(_pages(), [], {}),
    )
    assert queried_dates == [
        date(2026, 11, 26),
        TRADING_DAY,
        date(2026, 11, 28),
    ]
    assert summary.new_rows_stored == 0


def test_missing_bse_id_uses_deterministic_sha256() -> None:
    row = {
        "SCRIP_CD": 123456,
        "HEADLINE": "Observed headline",
        "DT_TM": "2026-11-27T09:00:00",
        "DissemDT": "2026-11-27T09:05:00",
    }
    normalized = _normalized_row(
        row,
        "2026-12-01T10:00:00+05:30",
        Path("data/raw/bse_announcements/date=2026-11-27/page_0001.json"),
    )
    expected = hashlib.sha256(
        b"123456\x1f2026-11-27T09:05:00+05:30\x1fObserved headline"
    ).hexdigest()
    assert normalized["ann_id"] == expected


def test_bad_day_is_recorded_and_later_day_continues(cfg) -> None:  # type: ignore[no-untyped-def]
    setup_logging(level="CRITICAL", log_file=None)
    first_day = date(2026, 11, 26)
    data = cfg.data.model_copy(
        update={
            "start_date": first_day,
            "end_date": TRADING_DAY,
            "request_delay_seconds": 0.0,
            "max_retries": 0,
        }
    )
    cfg = cfg.model_copy(update={"data": data})
    queried_days: list[date] = []

    class MixedDayBSE(FixtureBSE):
        def announcements(self, page_no: int = 1, **kwargs: object) -> dict[str, Any]:
            requested_day = kwargs["from_date"].date()  # type: ignore[union-attr]
            queried_days.append(requested_day)
            if requested_day == first_day:
                raise ConnectionError("simulated bad day")
            return {"Table": [], "Table1": [{"ROWCNT": 0}]}

    result = run_announcements(
        cfg,
        mode="backfill",
        today=TRADING_DAY,
        client_factory=lambda **_: MixedDayBSE(_pages(), [], {}),
    )
    state = json.loads(Path(cfg.paths.announcement_state).read_text(encoding="utf-8"))
    assert queried_days == [first_day, TRADING_DAY]
    assert [day.status for day in result.days] == ["failed", "completed"]
    assert first_day.isoformat() in state["failed_days"]
    assert TRADING_DAY.isoformat() in state["completed_days"]


def test_backfill_keeps_today_pending_until_2130_then_refetches(cfg) -> None:  # type: ignore[no-untyped-def]
    setup_logging(level="CRITICAL", log_file=None)
    cfg = _quick_cfg(cfg)
    calls: list[int] = []

    def factory(**_: object) -> FixtureBSE:
        return FixtureBSE([{"Table": [], "Table1": [{"ROWCNT": 0}]}], calls, {})

    before_cutoff = run_announcements(
        cfg,
        mode="backfill",
        now=datetime(2026, 11, 27, 21, 29, 59, tzinfo=ZoneInfo("Asia/Kolkata")),
        client_factory=factory,
    )
    state_path = Path(cfg.paths.announcement_state)
    pending_state = json.loads(state_path.read_text(encoding="utf-8"))
    assert before_cutoff.days[0].status == "pending"
    assert TRADING_DAY.isoformat() in pending_state["pending_days"]
    assert TRADING_DAY.isoformat() not in pending_state["completed_days"]
    assert calls == [1]

    after_cutoff = run_announcements(
        cfg,
        mode="backfill",
        now=datetime(2026, 11, 27, 21, 30, 0, tzinfo=ZoneInfo("Asia/Kolkata")),
        client_factory=factory,
    )
    completed_state = json.loads(state_path.read_text(encoding="utf-8"))
    assert after_cutoff.days[0].status == "completed"
    assert TRADING_DAY.isoformat() in completed_state["completed_days"]
    assert TRADING_DAY.isoformat() not in completed_state["pending_days"]
    assert calls == [1, 1]
    assert not _can_mark_complete(
        date(2026, 11, 28),
        TRADING_DAY,
        datetime(2026, 11, 27, 21, 30, tzinfo=ZoneInfo("Asia/Kolkata")),
    )


def test_backfill_includes_weekends_when_configured(cfg) -> None:  # type: ignore[no-untyped-def]
    setup_logging(level="CRITICAL", log_file=None)
    start = date(2026, 11, 27)
    end = date(2026, 12, 1)
    data = cfg.data.model_copy(update={"start_date": start, "end_date": date(2026, 12, 2)})
    cfg = cfg.model_copy(update={"data": data})
    requested_days: list[date] = []

    class EmptyDayBSE(FixtureBSE):
        def announcements(self, page_no: int = 1, **kwargs: object) -> dict[str, Any]:
            requested_days.append(kwargs["from_date"].date())  # type: ignore[union-attr]
            return {"Table": [], "Table1": [{"ROWCNT": 0}]}

    summary = run_announcements(
        cfg,
        mode="backfill",
        today=end,
        now=datetime(2026, 12, 1, 21, 30, tzinfo=ZoneInfo("Asia/Kolkata")),
        client_factory=lambda **_: EmptyDayBSE(_pages(), [], {}),
    )

    assert cfg.data.include_weekends is True
    assert requested_days == [
        date(2026, 11, 27),
        date(2026, 11, 28),
        date(2026, 11, 29),
        date(2026, 11, 30),
        date(2026, 12, 1),
    ]
    assert [item.trading_day for item in summary.days] == requested_days


def test_26_page_day_resumes_only_two_failed_pages(cfg: TremorConfig) -> None:
    local = _quick_cfg(cfg)
    local = local.model_copy(
        update={"backfill": local.backfill.model_copy(update={"announcement_page_size": 1})}
    )
    sample = _pages()[0]["Table"][0]
    pages = [
        {"Table": [dict(sample, NEWSID=f"event-{page}")], "Table1": [{"ROWCNT": 26}]}
        for page in range(1, 27)
    ]
    calls: list[int] = []
    failures = {12: 1, 25: 1}

    def factory(**_: object) -> FixtureBSE:
        return FixtureBSE(pages, calls, failures)

    first = run_announcements(local, "backfill", today=TRADING_DAY, client_factory=factory)
    assert first.days[0].status == "failed"
    assert calls == list(range(1, 27))
    calls.clear()
    second = run_announcements(local, "backfill", today=TRADING_DAY, client_factory=factory)
    assert second.days[0].status == "completed"
    assert calls == [12, 25]
    assert json.loads(local.paths.announcement_state.read_text(encoding="utf-8"))["day_details"][
        str(TRADING_DAY)
    ] == {
        "rowcnt": 26,
        "pages_expected": 26,
        "pages_fetched": 26,
        "rows_stored": 26,
        "normalized_unique_rows": 26,
    }


def test_day_with_wrong_page_lengths_cannot_complete(cfg: TremorConfig) -> None:
    local = _quick_cfg(cfg)
    pages = _pages()
    pages[0]["Table"] += pages[1]["Table"][:1]
    pages[1]["Table"] = pages[1]["Table"][1:]
    result = run_announcements(
        local,
        "backfill",
        today=TRADING_DAY,
        client_factory=lambda **_: FixtureBSE(pages, [], {}),
    )
    assert result.days[0].status == "failed"
    checkpoint = json.loads(local.paths.announcement_state.read_text(encoding="utf-8"))
    assert str(TRADING_DAY) not in checkpoint["completed_days"]
    assert str(TRADING_DAY) in checkpoint["refresh_days"]
