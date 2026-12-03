"""Expose collector retry boundaries to optional request observation.

Phase: 1 | Requirements: N3, N7
In: collector operations with bounded retries.
Out: worker-local observation of final outcomes.
Rule: ordinary ingestion works without an observer.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from contextvars import ContextVar
from functools import wraps
from typing import ParamSpec, TypeVar

import requests

from tremor.core.logging import get_logger

log = get_logger(__name__)
retry_observer: ContextVar[Callable[[], AbstractContextManager[None]] | None] = ContextVar(
    "http_retry_observer", default=None
)
_P = ParamSpec("_P")
_T = TypeVar("_T")


def track_request_retries(operation: Callable[_P, _T]) -> Callable[_P, _T]:
    @wraps(operation)
    def wrapped(*args: _P.args, **kwargs: _P.kwargs) -> _T:
        observe = retry_observer.get()
        if observe is None:
            return operation(*args, **kwargs)
        with observe():
            return operation(*args, **kwargs)

    return wrapped


def is_transient_http_error(error: BaseException) -> bool:
    if isinstance(
        error, (ConnectionError, TimeoutError, requests.ConnectionError, requests.Timeout)
    ):
        return True
    return (
        isinstance(error, requests.HTTPError)
        and error.response is not None
        and error.response.status_code >= 500
    )
