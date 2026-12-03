"""Atomic, repeatable I/O helpers for raw responses and partitioned tables.

Phase: 1 | Requirements: N3, N7
In: JSON-compatible responses, JSON state, and pandas DataFrames.
Out: immutable raw JSON / Parquet partitions and replaceable state files.
Rule: Raw response files are never overwritten.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from collections.abc import Mapping
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd

_KOLKATA = ZoneInfo("Asia/Kolkata")


def sha256_payload(payload: bytes) -> str:
    """Return the lowercase SHA-256 hex digest of ``payload``."""
    return hashlib.sha256(payload).hexdigest()


def _atomic_write(path: Path, payload: bytes, *, replace: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=f".{path.name}.", suffix=".tmp", dir=path.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
        temporary.write(payload)
        temporary.flush()
        os.fsync(temporary.fileno())

    try:
        if replace:
            for attempt in range(5):
                try:
                    temporary_path.replace(path)
                except PermissionError as exc:
                    # Windows readers can briefly prevent replacement of an open file.
                    if getattr(exc, "winerror", None) not in {5, 32} or attempt == 4:
                        raise
                    time.sleep(0.01 * (attempt + 1))
                else:
                    break
        else:
            os.link(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def write_raw_json(
    path: str | Path,
    response: Any,
    request_params: Mapping[str, Any],
    fetched_at: datetime | None = None,
) -> Path:
    """Atomically save a response with its request parameters and aware fetch time.

    The decoded response object is placed unchanged under ``response``. Existing raw files
    raise ``FileExistsError`` rather than being replaced.
    """
    timestamp = fetched_at or datetime.now(_KOLKATA)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("fetched_at must be timezone-aware")

    target = Path(path)
    envelope = {
        "fetched_at": timestamp.isoformat(),
        "request_params": dict(request_params),
        "response": response,
    }
    payload = json.dumps(envelope, ensure_ascii=False, default=str, indent=2).encode("utf-8")
    _atomic_write(target, payload, replace=False)
    return target


def append_parquet_partition(
    frame: pd.DataFrame,
    directory: str | Path,
    partition_values: Mapping[str, str],
) -> Path:
    """Append an immutable, content-addressed Parquet partition and return its path.

    Writing identical frame content to the same partition is idempotent.
    """
    target_dir = Path(directory)
    for key, value in partition_values.items():
        target_dir /= f"{quote(key, safe='')}={quote(value, safe='')}"
    target_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".part-", suffix=".parquet", dir=target_dir, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)

    try:
        frame.to_parquet(temporary_path, index=False)
        digest = sha256_payload(temporary_path.read_bytes())
        partition_path = target_dir / f"part-{digest}.parquet"
        with suppress(FileExistsError):
            os.link(temporary_path, partition_path)
        return partition_path
    finally:
        temporary_path.unlink(missing_ok=True)


def read_state(path: str | Path) -> dict[str, Any]:
    """Read a JSON state file, returning an empty mapping when it does not exist."""
    state_path = Path(path)
    if not state_path.exists():
        return {}
    for attempt in range(5):
        try:
            payload = state_path.read_text(encoding="utf-8")
        except PermissionError:
            # Opening can also fail while Windows is replacing the directory entry.
            if os.name != "nt" or attempt == 4:
                raise
            time.sleep(0.01 * (attempt + 1))
        else:
            break
    value = json.loads(payload)
    if not isinstance(value, dict):
        raise ValueError(f"state file must contain a JSON object: {state_path}")
    return value


def write_state(path: str | Path, state: Mapping[str, Any]) -> Path:
    """Atomically replace a small JSON state file such as a collector watermark."""
    payload = json.dumps(dict(state), ensure_ascii=False, default=str, indent=2).encode("utf-8")
    target = Path(path)
    _atomic_write(target, payload, replace=True)
    return target
