"""Network-free tests for BSE schema probing and raw sample persistence."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from tremor.ingest import probe_bse


class FakeClient:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.calls = 0

    def __enter__(self) -> FakeClient:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def announcements_page(self, page_no: int, trading_day: date) -> dict[str, Any]:
        assert page_no == 1
        assert trading_day == date(2026, 11, 30)
        self.calls += 1
        return self.response


def test_probe_saves_and_displays_only_observed_fields(
    cfg,
    monkeypatch,
    capsys,  # type: ignore[no-untyped-def]
) -> None:
    response = {
        "Table": [{"ObservedCode": "123", "ObservedPDF": "https://example.test/a.pdf"}],
        "Table1": [{"ROWCNT": 1}],
    }
    fake = FakeClient(response)
    monkeypatch.setattr(probe_bse, "BSEClient", lambda _: fake)

    path = probe_bse.inspect_bse_sample(cfg, date(2026, 11, 30))
    output = capsys.readouterr().out
    saved = json.loads(path.read_text(encoding="utf-8"))

    assert path == Path(cfg.paths.data_raw) / "probe" / "bse_announcements_sample.json"
    assert saved["response"] == response
    assert "ObservedCode" in output
    assert "ObservedPDF" in output
    assert "ROWCNT: 1" in output
    assert "ObservedPDF:" in output
    assert fake.calls == 1

    probe_bse.inspect_bse_sample(cfg, date(2026, 11, 30))
    assert fake.calls == 1
