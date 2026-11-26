"""Stage helper so every pipeline step logs start, duration, row counts and failures."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from tremor.core.logging import get_logger

log = get_logger(__name__)


@contextmanager
def log_stage(name: str, **ctx: Any) -> Iterator[dict[str, Any]]:
    """Usage::

    with log_stage("prep.labels", horizon=5) as stage:
        ...
        stage["rows_out"] = len(df)
    """
    info: dict[str, Any] = dict(ctx)
    log.info("stage start: %s", name, extra={"ctx": {"stage": name, **ctx}})
    t0 = time.perf_counter()
    try:
        yield info
    except Exception:
        log.exception("stage failed: %s", name, extra={"ctx": {"stage": name, **info}})
        raise
    info["seconds"] = round(time.perf_counter() - t0, 3)
    log.info("stage done: %s", name, extra={"ctx": {"stage": name, **info}})
