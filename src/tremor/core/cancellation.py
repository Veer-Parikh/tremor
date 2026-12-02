"""Expose cooperative stop checks to collector loops.

Phase: 1 | Requirements: N3
In: optional worker-local cancellation callback.
Out: a cancellation checkpoint between bounded work units.
Rule: normal collector calls are unaffected when no callback is installed.
"""

from collections.abc import Callable
from contextvars import ContextVar

from tremor.core.logging import get_logger

log = get_logger(__name__)
cancel_check: ContextVar[Callable[[], None] | None] = ContextVar("cancel_check", default=None)


def check_cancelled() -> None:
    check = cancel_check.get()
    if check is not None:
        check()
