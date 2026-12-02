"""Tests for immutable raw writes, append-only partitions, and mutable state files."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from tremor.common.io import (
    append_parquet_partition,
    read_state,
    sha256_payload,
    write_raw_json,
    write_state,
)


def test_raw_json_is_aware_atomic_and_immutable(tmp_path: Path) -> None:
    destination = tmp_path / "raw" / "sample.json"
    fetched_at = datetime(2026, 12, 1, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
    response = {"Table": [{"observed_field": "original"}]}

    written = write_raw_json(
        destination,
        response,
        {"page_no": 1},
        fetched_at=fetched_at,
    )
    saved = json.loads(written.read_text(encoding="utf-8"))
    assert saved["response"] == response
    assert saved["request_params"] == {"page_no": 1}
    assert saved["fetched_at"] == fetched_at.isoformat()

    with pytest.raises(FileExistsError):
        write_raw_json(destination, {"replacement": True}, {})


def test_raw_json_rejects_naive_fetch_time(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        write_raw_json(tmp_path / "sample.json", {}, {}, datetime(2026, 12, 1))


def test_parquet_partition_is_content_addressed_and_idempotent(tmp_path: Path) -> None:
    frame = pd.DataFrame({"value": [1, 2]})
    first = append_parquet_partition(frame, tmp_path, {"date": "2026-12-01"})
    second = append_parquet_partition(frame, tmp_path, {"date": "2026-12-01"})

    assert first == second
    assert pd.read_parquet(first).equals(frame)
    assert list(first.parent.glob("*.parquet")) == [first]


def test_state_round_trip_and_payload_hash(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    assert read_state(path) == {}
    write_state(path, {"watermark": "2026-12-01"})
    assert read_state(path) == {"watermark": "2026-12-01"}
    assert (
        sha256_payload(b"tremor")
        == "863f81743c31cd191b0772f9539e2e771ede0b601558b88bd78bf4c0262d6998"
    )


def test_state_must_be_json_object(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        read_state(path)
