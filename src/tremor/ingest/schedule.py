"""Weekday scheduler for incremental BSE announcement collection.

Phase: 1 | Requirements: F1, N3, N7
In: validated schedule settings and the announcement collector.
Out: weekday incremental runs during the configured window and one catch-up run.
Rule: All scheduler times use the configured Asia/Kolkata timezone.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.ingest.announcements import run_announcements

log = get_logger(__name__)
ScheduleJob = Callable[[], object]


def _run_incremental(cfg: TremorConfig) -> None:
    """Run one incremental collection; the collector logs row/page/retry metrics."""
    run_announcements(cfg, mode="incremental")


def build_scheduler(
    cfg: TremorConfig,
    incremental_job: ScheduleJob | None = None,
) -> BlockingScheduler:
    """Build, but do not start, the configured weekday BSE scheduler."""
    timezone = ZoneInfo(cfg.market.timezone)
    weekdays = ",".join(cfg.schedule.weekdays)
    start = cfg.schedule.window_start
    end = cfg.schedule.window_end

    def run_during_window() -> None:
        current = datetime.now(timezone)
        now = current.time().replace(tzinfo=None)
        elapsed_minutes = current.hour * 60 + current.minute - start.hour * 60 - start.minute
        if (
            start <= now <= end
            and elapsed_minutes >= 0
            and elapsed_minutes % cfg.schedule.interval_minutes == 0
        ):
            (incremental_job or (lambda: _run_incremental(cfg)))()

    def run_catchup() -> None:
        (incremental_job or (lambda: _run_incremental(cfg)))()

    scheduler = BlockingScheduler(timezone=timezone)
    scheduler.add_job(
        run_during_window,
        CronTrigger(
            day_of_week=weekdays,
            hour=f"{start.hour}-{end.hour}",
            minute="*",
            timezone=timezone,
        ),
        id="bse-announcements-incremental",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    scheduler.add_job(
        run_catchup,
        CronTrigger(
            day_of_week=weekdays,
            hour=cfg.schedule.catchup_time.hour,
            minute=cfg.schedule.catchup_time.minute,
            timezone=timezone,
        ),
        id="bse-announcements-catchup",
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )
    return scheduler


def main() -> None:
    """Load project configuration and start the persistent scheduler."""
    from tremor.cli import bootstrap

    cfg = bootstrap(None)
    scheduler = build_scheduler(cfg)
    log.info(
        "Starting BSE announcement schedule",
        extra={
            "ctx": {
                "timezone": cfg.market.timezone,
                "interval_minutes": cfg.schedule.interval_minutes,
                "window_start": cfg.schedule.window_start.isoformat(),
                "window_end": cfg.schedule.window_end.isoformat(),
                "catchup_time": cfg.schedule.catchup_time.isoformat(),
                "weekdays": cfg.schedule.weekdays,
            }
        },
    )
    scheduler.start()


if __name__ == "__main__":
    main()
