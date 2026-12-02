"""Network-free tests for BSE response validation and day-scoped pagination."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from tremor.ingest.bse_client import BSEClient


class FakeBSE:
    def __init__(self, pages: list[dict[str, Any]]) -> None:
        self.pages = pages
        self.page_calls: list[int] = []

    def __enter__(self) -> FakeBSE:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def announcements(self, page_no: int = 1, **_: object) -> dict[str, Any]:
        self.page_calls.append(page_no)
        return self.pages[page_no - 1]


def _response(rows: list[dict[str, int]], total: int) -> dict[str, Any]:
    return {"Table": rows, "Table1": [{"ROWCNT": total}]}


def test_fetch_announcements_reads_pages_without_mapping_rows(cfg) -> None:  # type: ignore[no-untyped-def]
    fake = FakeBSE(
        [
            _response([{"source_key_a": 1}, {"source_key_b": 2}], 3),
            _response([{"source_key_c": 3}], 3),
        ]
    )
    client = BSEClient(cfg, client_factory=lambda **_: fake)

    with client:
        client.delay_seconds = 0
        rows, total = client.fetch_announcements(date(2026, 12, 1))

    assert total == 3
    assert rows == [
        {"source_key_a": 1},
        {"source_key_b": 2},
        {"source_key_c": 3},
    ]
    assert fake.page_calls == [1, 2]
    assert Path(cfg.paths.bse_downloads).is_dir()


def test_page_requires_open_client(cfg) -> None:  # type: ignore[no-untyped-def]
    client = BSEClient(cfg, client_factory=lambda **_: FakeBSE([]))
    try:
        client.announcements_page(1, date(2026, 12, 1))
    except RuntimeError as error:
        assert "with block" in str(error)
    else:
        raise AssertionError("an unopened client must fail")


def test_page_uses_full_ist_calendar_day(cfg) -> None:  # type: ignore[no-untyped-def]
    captured: dict[str, datetime] = {}

    class CaptureBSE(FakeBSE):
        def announcements(self, page_no: int = 1, **kwargs: Any) -> dict[str, Any]:
            captured["from_date"] = kwargs["from_date"]
            captured["to_date"] = kwargs["to_date"]
            return _response([], 0)

    client = BSEClient(cfg, client_factory=lambda **_: CaptureBSE([]))
    with client:
        client.delay_seconds = 0
        client.announcements_page(1, date(2026, 11, 28))

    ist = ZoneInfo("Asia/Kolkata")
    assert captured["from_date"] == datetime(2026, 11, 28, 0, 0, 0, tzinfo=ist)
    assert captured["to_date"] == datetime(2026, 11, 28, 23, 59, 59, tzinfo=ist)
    assert captured["from_date"].utcoffset() == captured["to_date"].utcoffset()


def test_bhavcopy_report_uses_the_open_bse_session(cfg, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    captured: dict[str, object] = {}

    class BhavcopyBSE(FakeBSE):
        def bhavcopyReport(self, report_date: datetime, folder: Path) -> Path:  # noqa: N802
            captured["date"] = report_date
            captured["folder"] = folder
            destination = folder / "sample.CSV"
            destination.write_text("TradDt\n2026-09-07\n", encoding="utf-8")
            return destination

    client = BSEClient(cfg, client_factory=lambda **_: BhavcopyBSE([]))
    with client:
        client.delay_seconds = 0
        path = client.bhavcopy_report(date(2026, 9, 7), tmp_path)

    assert path.exists()
    assert captured["date"] == datetime(2026, 9, 7)
    assert captured["folder"] == tmp_path


def test_total_rows_rejects_ambiguous_shape() -> None:
    try:
        BSEClient.total_rows({"Table1": [{"ROWCNT": "3"}]})
    except ValueError as error:
        assert "non-negative integer" in str(error)
    else:
        raise AssertionError("invalid row counts must fail")


def test_retry_reopens_bse_session(cfg) -> None:  # type: ignore[no-untyped-def]
    response = _response([{"observed_key": 1}], 1)
    factory_calls = 0
    fail_once = True

    class RetryBSE(FakeBSE):
        def announcements(self, page_no: int = 1, **_: object) -> dict[str, Any]:
            nonlocal fail_once
            if fail_once:
                fail_once = False
                raise TimeoutError("simulated timeout")
            return response

    def factory(**_: object) -> RetryBSE:
        nonlocal factory_calls
        factory_calls += 1
        return RetryBSE([response])

    client = BSEClient(cfg, client_factory=factory)
    client.delay_seconds = 0
    client.retry_initial_wait_seconds = 0
    client.retry_jitter_seconds = 0

    with client:
        result = client.announcements_page(1, date(2026, 12, 1))

    assert result == response
    assert factory_calls == 2
    assert client.retry_count == 1
    assert client.session_restarts == 1
