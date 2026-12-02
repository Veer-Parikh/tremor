"""Fixture-backed orchestration test; the shared autouse fixture blocks network access."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from tremor.common.io import write_state
from tremor.core.config import TremorConfig
from tremor.pipeline import data as data_pipeline

_FIXTURE = Path(__file__).parent / "fixtures" / "bse_announcements_two_pages.json"
_DAY = date(2026, 11, 27)


def _write_table(path: Path, frame: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path, index=False)


def _hashes(cfg: TremorConfig) -> dict[str, str]:
    roots = [
        Path(cfg.paths.data_interim),
        Path(cfg.paths.announcement_state).parent,
    ]
    files = sorted({path for root in roots for path in root.rglob("*") if path.is_file()})
    return {
        str(path.relative_to(Path(cfg.paths.data_interim).parent)): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in files
    }


@pytest.mark.integration
def test_data_pipeline_is_ordered_and_rerun_artifacts_are_identical(
    cfg: TremorConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run all orchestration stages on tiny static tables and verify idempotent outputs."""
    data_cfg = cfg.data.model_copy(update={"start_date": _DAY, "end_date": date(2026, 11, 30)})
    run_cfg = cfg.model_copy(update={"data": data_cfg})
    fixture = json.loads(_FIXTURE.read_text(encoding="utf-8"))
    calls: list[str] = []

    def fake_master(config: TremorConfig) -> pd.DataFrame:
        calls.append("master")
        frame = pd.DataFrame(
            [
                {
                    "scrip_code": "111111",
                    "symbol": "FIXTURE",
                    "company_name": "Fixture Company Limited",
                    "isin": "INEXXXA01000",
                    "snapshot_date": _DAY,
                }
            ]
        )
        _write_table(
            Path(config.paths.data_interim) / "master" / "securities.parquet",
            frame,
        )
        return frame

    def fake_mapping(config: TremorConfig) -> pd.DataFrame:
        calls.append("master_map")
        frame = pd.DataFrame(
            [
                {
                    "scrip_code": "111111",
                    "price_ticker": "FIXTURE.NS",
                    "mapping_method": "isin_nse",
                    "no_price_source_reason": None,
                }
            ]
        )
        _write_table(Path(config.paths.data_interim) / "master" / "ticker_map.parquet", frame)
        return frame

    def fake_actions(_config: TremorConfig, _start: date, _end: date) -> pd.DataFrame:
        calls.append("corporate_actions")
        return pd.DataFrame(columns=["scrip_code", "ex_date", "action_type"])

    def fake_announcements(
        config: TremorConfig, mode: str, *, today: date | None = None
    ) -> SimpleNamespace:
        calls.append("announcements")
        rows = [row for page in fixture["pages"] for row in page["Table"]]
        frame = pd.DataFrame(
            [
                {
                    "ann_id": row["NEWSID"],
                    "scrip_code": str(row["SCRIP_CD"]),
                    "dissemination_time_ist": pd.Timestamp(row["DissemDT"]).tz_localize(
                        "Asia/Kolkata"
                    ),
                }
                for row in rows
            ]
        ).drop_duplicates("ann_id")
        _write_table(
            Path(config.paths.data_interim) / "announcements" / "month=2026-11" / "part.parquet",
            frame,
        )
        write_state(
            Path(config.paths.announcement_state),
            {"last_completed_day": today.isoformat() if today else "2026-11-27"},
        )
        assert mode == "incremental"
        return SimpleNamespace(rows_fetched=len(rows), new_rows_stored=len(frame))

    def fake_prices(
        config: TremorConfig,
        *,
        start: date,
        end: date,
        limit: int | None,
        mode: str,
    ) -> pd.DataFrame:
        calls.append("prices")
        assert (start, end, limit, mode) == (
            date(2025, 10, 23),
            date(2026, 11, 30),
            20,
            "incremental",
        )
        frame = pd.DataFrame(
            {
                "ticker": ["111111"],
                "date": [_DAY],
                "close": [10.0],
                "source": ["yfinance"],
            }
        )
        _write_table(
            Path(config.paths.data_interim)
            / "prices"
            / "ticker=111111"
            / "year=2026"
            / "part.parquet",
            frame,
        )
        _write_table(
            Path(config.paths.data_interim) / "calendar" / "trading_days.parquet",
            pd.DataFrame({"date": [_DAY]}),
        )
        return frame

    monkeypatch.setattr(data_pipeline, "build_company_master", fake_master)
    monkeypatch.setattr(data_pipeline, "collect_corporate_actions", fake_actions)
    monkeypatch.setattr(data_pipeline, "build_latest_ticker_map", fake_mapping)
    monkeypatch.setattr(data_pipeline, "run_announcements", fake_announcements)
    monkeypatch.setattr(data_pipeline, "collect_prices", fake_prices)

    first_report = data_pipeline.run(run_cfg, limit=20, end_date=date(2026, 11, 30))
    first_hashes = _hashes(run_cfg)
    first_calls = calls.copy()
    calls.clear()
    second_report = data_pipeline.run(run_cfg, limit=20, end_date=date(2026, 11, 30))
    second_hashes = _hashes(run_cfg)

    assert first_report == second_report
    assert first_hashes == second_hashes
    assert first_calls == [
        "master",
        "corporate_actions",
        "master_map",
        "announcements",
        "prices",
    ]
    assert calls == first_calls
    assert "Tremor data quality report" in first_report
