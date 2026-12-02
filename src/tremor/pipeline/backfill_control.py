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

import requests

from tremor.core.config import BackfillCfg
from tremor.core.logging import get_logger

log = get_logger(__name__)


class HostBusyError(RuntimeError):
    """Another process owns the requested host."""


class StopBackfill(KeyboardInterrupt):
    """Stop without being swallowed by provider retry loops."""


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
        self.done = self.failed = self.rate_limits = self.consecutive_limits = 0
        self.last_error: str | None = None
        self.delay = delay
        self.last_started: float | None = None

    def before(self) -> None:
        if self.deadline is not None and time.monotonic() >= self.deadline:
            raise StopBackfill("Reached --max-hours")
        if self.stop.is_set():
            raise StopBackfill(
                "Interrupted or stopped by another stage; resume with the same command"
            )

    def pace(self) -> None:
        self.before()
        if self.last_started is not None:
            self.stop.wait(max(0, self.delay - (time.monotonic() - self.last_started)))
        self.before()
        self.last_started = time.monotonic()

    def record(self, status: int | None) -> None:
        failed = status is None or status >= 400
        limited = status in (403, 429)
        self.window.append(failed)
        self.failed += int(failed)
        self.done += int(not failed)
        self.rate_limits += int(limited)
        self.consecutive_limits = self.consecutive_limits + 1 if limited else 0
        if failed:
            self.last_error = f"HTTP {status}" if status is not None else "HTTP transport failure"
        trip = None
        if self.consecutive_limits >= self.cfg.repeated_limit_responses:
            trip = f"{self.consecutive_limits} consecutive HTTP 403/429 responses"
        elif len(self.window) >= self.cfg.failure_min_requests:
            rate = sum(self.window) / len(self.window)
            if rate > self.cfg.failure_fraction:
                trip = f"Rolling request failure rate {rate:.1%} exceeds {self.cfg.failure_fraction:.1%}"
        if trip:
            self.last_error = trip
            self.stop.set()
        self.update(self)
        if trip:
            raise StopBackfill(trip)


active_health: ContextVar[RequestHealth | None] = ContextVar("backfill_health", default=None)


def _guarded(original: Callable[..., Any]) -> Callable[..., Any]:
    def request(session: Any, *args: Any, **kwargs: Any) -> Any:
        health = active_health.get()
        if health is None:
            return original(session, *args, **kwargs)
        health.pace()
        try:
            response = original(session, *args, **kwargs)
        except Exception:
            health.record(None)
            raise
        try:
            health.record(int(response.status_code))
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
    try:
        yield
    finally:
        requests.Session.request = standard  # type: ignore[method-assign]
        CurlSession.request = curl  # type: ignore[method-assign]
