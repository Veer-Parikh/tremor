"""Logging for every stage.

Rules (full version in docs/guides/logging.md):

* Modules do ``log = get_logger(__name__)`` at import time and never call ``print``.
* Only entry points (CLI, app, tests) call :func:`setup_logging`.
* Every run gets a ``run_id``; it is attached to every record so a run can be traced
  across stages and matched to the artifacts it saved.
* Pass structured context through ``extra={"ctx": {...}}``; it is rendered as fields.
* The log file is always JSON lines; the console is human-readable unless format=json.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_RUN_ID: str = "unset"
_STD_ATTRS = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime", "ctx_str"}


def new_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]


def current_run_id() -> str:
    return _RUN_ID


class _RunIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.run_id = _RUN_ID
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line; safe for containers and log shippers."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "run_id": getattr(record, "run_id", _RUN_ID),
            "msg": record.getMessage(),
        }
        ctx = getattr(record, "ctx", None)
        if isinstance(ctx, dict):
            payload.update(ctx)
        for key, value in vars(record).items():
            if key not in _STD_ATTRS and key not in {"ctx", "run_id"}:
                payload[key] = value
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


class ConsoleFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-7s %(name)s [%(run_id)s] %(message)s%(ctx_str)s")

    def format(self, record: logging.LogRecord) -> str:
        ctx = getattr(record, "ctx", None)
        record.ctx_str = (" " + json.dumps(ctx, default=str)) if ctx else ""
        return super().format(record)


def setup_logging(
    level: str = "INFO",
    fmt: str = "console",
    log_file: str | Path | None = None,
    rotate_mb: int = 10,
    backups: int = 5,
    run_id: str | None = None,
) -> str:
    """Configure the ``tremor`` logger tree. Idempotent. Returns the run id."""
    global _RUN_ID
    _RUN_ID = run_id or new_run_id()

    root = logging.getLogger("tremor")
    root.setLevel(level.upper())
    root.propagate = False
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(JsonFormatter() if fmt == "json" else ConsoleFormatter())
    console.addFilter(_RunIdFilter())
    root.addHandler(console)

    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=rotate_mb * 1024 * 1024, backupCount=backups, encoding="utf-8"
        )
        file_handler.setFormatter(JsonFormatter())
        file_handler.addFilter(_RunIdFilter())
        root.addHandler(file_handler)

    return _RUN_ID


def get_logger(name: str) -> logging.Logger:
    """Return a logger under the ``tremor`` namespace."""
    return logging.getLogger(name if name.startswith("tremor") else f"tremor.{name}")
