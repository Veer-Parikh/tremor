"""Network-free tests for the IndianAPI probe entry point."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd
import pytest

from tremor.ingest import probe_indianapi


class FakeProvider:
    calls: ClassVar[list[tuple[str, date, date, str]]] = []

    def __init__(self, _cfg: Any, *, raw_directory: Path) -> None:
        self.raw_directory = raw_directory
        self.is_configured = True

    def get_daily_prices_for_period(
        self, ticker: str, start: date, end: date, period: str
    ) -> tuple[pd.DataFrame, Path, datetime, dict[str, str]]:
        self.calls.append((ticker, start, end, period))
        raw_path = self.raw_directory / f"{ticker}.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(
            json.dumps({"datasets": [{"metric": "Price"}]}),
            encoding="utf-8",
        )
        bars = pd.DataFrame({"date": [date(2026, 1, 1)], "close": [100.0]})
        return (
            bars,
            raw_path,
            datetime.fromisoformat("2026-12-01T10:00:00+05:30"),
            {"X-RateLimit-Remaining": "499"},
        )


def test_probe_requests_max_history_for_three_configured_roles(
    cfg: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    cfg = cfg.model_copy(
        update={"paths": cfg.paths.model_copy(update={"data_raw": tmp_path / "raw"})}
    )
    FakeProvider.calls = []
    monkeypatch.setattr(probe_indianapi, "IndianAPIProvider", FakeProvider)

    results = probe_indianapi.run_probe(cfg)

    assert {row["role"] for row in results} == {"large_cap", "small_cap", "recent_split"}
    assert {call[0] for call in FakeProvider.calls} == {"RELIANCE", "KESORAMIND", "INTERARCH"}
    assert all(call[3] == "max" for call in FakeProvider.calls)
    assert all(row["response_metrics"] == ["Price"] for row in results)


def test_probe_stops_before_requests_without_api_key(cfg: Any, monkeypatch: Any) -> None:
    class MissingProvider:
        def __init__(self, _cfg: Any, *, raw_directory: Path) -> None:
            self.is_configured = False

    monkeypatch.setattr(probe_indianapi, "IndianAPIProvider", MissingProvider)

    with pytest.raises(RuntimeError, match="probe made no requests"):
        probe_indianapi.run_probe(cfg)
