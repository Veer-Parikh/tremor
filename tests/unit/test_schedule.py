"""Tests for configured weekday and catch-up scheduler job registration."""

from __future__ import annotations

from tremor.ingest.schedule import build_scheduler


def test_schedule_registers_window_and_catchup_jobs(cfg) -> None:  # type: ignore[no-untyped-def]
    scheduler = build_scheduler(cfg, incremental_job=lambda: None)
    jobs = {job.id: job for job in scheduler.get_jobs()}

    assert set(jobs) == {"bse-announcements-incremental", "bse-announcements-catchup"}
    assert str(jobs["bse-announcements-incremental"].trigger.timezone) == "Asia/Kolkata"
    assert str(jobs["bse-announcements-catchup"].trigger.timezone) == "Asia/Kolkata"
    assert "hour='21'" in str(jobs["bse-announcements-catchup"].trigger)
