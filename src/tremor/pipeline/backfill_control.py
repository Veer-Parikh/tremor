"""Coordinate host ownership and observe request outcomes during a backfill.

Phase: 1 | Requirements: N2, N3, N7
In: stage guard and HTTP transport calls.
Out: OS-held locks and rolling request health.
Rule: release ownership on process exit and stop before further requests on a trip.
"""

from __future__ import annotations

import os
import sys
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from threading import Event
from typing import Any
from urllib.parse import urlparse

import requests

from tremor.core.config import BackfillCfg
from tremor.core.http_retry import retry_observer
from tremor.core.logging import get_logger

log = get_logger(__name__)


class HostBusyError(RuntimeError):
    """Another process owns the requested host."""


class StopBackfill(KeyboardInterrupt):
    """Stop without being swallowed by provider retry loops."""


class StageTrip(StopBackfill):
    """Pause only the stage whose provider tripped the breaker."""


@contextmanager
def host_lock(path: Path, *, wait: bool = False) -> Iterator[None]:
    """An advisory lock whose ownership ends with the handle, even after a crash."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if not wait:
                    raise HostBusyError(f"Lock held: {path.name}") from exc
                time.sleep(0.05)
        try:
            yield
        finally:
            handle.seek(0)
            if sys.platform == "win32":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle, fcntl.LOCK_UN)


class RequestHealth:
    """Track stage-level HTTP results for both requests and Yahoo's curl transport."""

    def __init__(
        self,
        cfg: BackfillCfg,
        stop: Event,
        deadline: float | None,
        update: Callable[[RequestHealth], None],
        delay: float = 0,
    ) -> None:
        self.cfg = cfg
        self.stop = stop
        self.deadline = deadline
        self.update = update
        self.window: deque[bool] = deque(maxlen=cfg.failure_window)
        self.done = self.failed = self.retried = self.rate_limits = self.consecutive_limits = 0
        self.last_error: str | None = None
        self.trip_reason: str | None = None
        self.base_delay = self.delay = delay
        self.last_started: float | None = None
        self.transport_streak = self.success_streak = 0
        self.backoff = self.backoff_until = 0.0
        self.pending_attempts: dict[tuple[str, str, str], int | None] | None = None

    def before(self, *, cooling_down: bool = False) -> None:
        if self.deadline is not None and time.monotonic() >= self.deadline:
            raise StopBackfill("Reached --max-hours")
        if self.stop.is_set():
            raise StopBackfill("Interrupted; resume with the same command")
        if self.trip_reason is not None and not cooling_down:
            raise StageTrip(self.trip_reason)

    def wait(self, seconds: float, *, cooling_down: bool = False) -> None:
        if self.deadline is not None:
            seconds = min(seconds, self.deadline - time.monotonic())
        self.stop.wait(max(0, seconds))
        self.before(cooling_down=cooling_down)

    def pace(self) -> None:
        self.before()
        earliest = self.backoff_until
        if self.last_started is not None:
            earliest = max(earliest, self.last_started + self.delay)
        if earliest > time.monotonic():
            self.wait(earliest - time.monotonic())
        self.last_started = time.monotonic()

    def observe_attempt(self, status: int | None, *, announcement: bool = False) -> None:
        limited = status in (403, 429)
        self.rate_limits += int(limited)
        self.consecutive_limits = self.consecutive_limits + 1 if limited else 0
        if self.consecutive_limits >= self.cfg.repeated_limit_responses:
            self.trip(f"{self.consecutive_limits} consecutive HTTP 403/429 responses")
        if status is None:
            self.transport_streak += 1
            steps = self.cfg.transport_backoff_seconds
            self.backoff = steps[min(self.transport_streak, len(steps)) - 1]
            self.backoff_until = time.monotonic() + self.backoff
        elif status < 400:
            self.transport_streak = 0
            self.backoff = self.backoff_until = 0
        if not announcement:
            return
        if status is None:
            self.delay = min(
                max(self.base_delay, self.cfg.announcement_spacing_max_seconds),
                self.delay * self.cfg.announcement_spacing_multiplier,
            )
        self.success_streak = self.success_streak + 1 if status is not None and status < 400 else 0
        if self.success_streak >= self.cfg.announcement_spacing_reset_successes:
            self.delay = self.base_delay

    def trip(self, message: str) -> None:
        self.last_error = self.trip_reason = message
        self.update(self)
        raise StageTrip(message)

    def reset_breaker(self) -> None:
        self.trip_reason = None
        self.window.clear()
        self.consecutive_limits = self.transport_streak = 0
        self.backoff = self.backoff_until = 0

    def record(
        self,
        status: int | None,
        *,
        handled_status: bool = False,
        observed: bool = False,
        recovered: bool = False,
    ) -> None:
        if not observed:
            self.observe_attempt(status)
        failed = not handled_status and (status is None or status >= 400)
        self.window.append(failed)
        self.failed += int(failed)
        self.done += int(not failed)
        self.retried += int(recovered and not failed)
        if failed:
            self.last_error = f"HTTP {status}" if status is not None else "HTTP transport failure"
        if len(self.window) >= self.cfg.failure_min_requests:
            rate = sum(self.window) / len(self.window)
            if rate > self.cfg.failure_fraction:
                self.trip(
                    f"Rolling final request failure rate {rate:.1%} exceeds {self.cfg.failure_fraction:.1%}"
                )
        self.update(self)

    def outcome(
        self,
        key: tuple[str, str, str],
        status: int | None,
        *,
        handled_status: bool = False,
        announcement: bool = False,
    ) -> None:
        self.observe_attempt(status, announcement=announcement)
        pending = self.pending_attempts
        if pending is not None and not handled_status and (status is None or status >= 400):
            pending[key] = status
            self.update(self)
            return
        recovered = pending is not None and key in pending
        if recovered and pending is not None:
            pending.pop(key)
        if recovered:
            location = urlparse(key[1])
            log.info("HTTP retried successfully at %s%s", location.hostname, location.path)
        self.record(status, handled_status=handled_status, observed=True, recovered=recovered)

    @contextmanager
    def retry_scope(self) -> Iterator[None]:
        if self.pending_attempts is not None:
            yield
            return
        pending: dict[tuple[str, str, str], int | None] = {}
        self.pending_attempts = pending
        try:
            yield
        finally:
            self.pending_attempts = None
            if sys.exc_info()[0] is None or isinstance(sys.exc_info()[1], Exception):
                for key, status in pending.items():
                    location = urlparse(key[1])
                    log.warning(
                        "HTTP final request failure at %s%s", location.hostname, location.path
                    )
                    self.record(status, observed=True)


active_health: ContextVar[RequestHealth | None] = ContextVar("backfill_health", default=None)


@contextmanager
def observe_retries() -> Iterator[None]:
    health = active_health.get()
    if health is None:
        yield
    else:
        with health.retry_scope():
            yield


def _guarded(original: Callable[..., Any]) -> Callable[..., Any]:
    def request(session: Any, *args: Any, **kwargs: Any) -> Any:
        health = active_health.get()
        if health is None:
            return original(session, *args, **kwargs)
        method = str(kwargs.get("method", args[0] if args else ""))
        target = str(kwargs.get("url", args[1] if len(args) > 1 else ""))
        params = repr(kwargs.get("params"))
        url = urlparse(target)
        announcement = url.hostname == "api.bseindia.com" and "AnnSubCategoryGetData" in url.path
        key = (method, target.split("?", 1)[0], "") if announcement else (method, target, params)
        health.pace()
        try:
            response = original(session, *args, **kwargs)
        except Exception:
            log.warning("HTTP transport attempt errored at %s%s", url.hostname, url.path)
            health.outcome(key, None, announcement=announcement)
            raise
        try:
            status = int(response.status_code)
            historical_filing = url.hostname in {
                "nsearchives.nseindia.in",
                "nsearchives.nseindia.com",
            } and url.path.startswith("/corporate/xbrl/")
            attachment = url.hostname in {
                "www.bseindia.com",
                "bseindia.com",
            } and url.path.startswith(
                ("/xml-data/corpfiling/AttachHis/", "/xml-data/corpfiling/AttachLive/")
            )
            health.outcome(
                key,
                status,
                announcement=announcement,
                handled_status=status in (404, 410) and (historical_filing or attachment),
            )
        except StopBackfill:
            response.close()
            raise
        return response

    return request


@contextmanager
def protect_requests() -> Iterator[None]:
    """Install per-thread observation on the transports used by the collectors."""
    from curl_cffi.requests import Session as CurlSession

    standard = requests.Session.request
    curl = CurlSession.request
    requests.Session.request = _guarded(standard)  # type: ignore[method-assign]
    CurlSession.request = _guarded(curl)  # type: ignore[method-assign]
    token = retry_observer.set(observe_retries)
    try:
        yield
    finally:
        retry_observer.reset(token)
        requests.Session.request = standard  # type: ignore[method-assign]
        CurlSession.request = curl  # type: ignore[method-assign]
