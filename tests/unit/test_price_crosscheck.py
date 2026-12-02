"""Network-free tests for cross-check report generation and CLI wiring."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
from typer.testing import CliRunner

from tremor.cli import app
from tremor.ingest import price_crosscheck
from tremor.ingest.price_crosscheck import run_price_crosscheck


class FakeProvider:
    def __init__(self, shift: float) -> None:
        self.shift = shift

    def get_daily_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "date": [date(2026, 11, 27), date(2026, 11, 30)],
                "close": [100.0 + self.shift, 200.0 + self.shift],
            }
        )


class ConfiguredIndianAPI:
    def __init__(self, cfg: Any) -> None:
        self.is_configured = True


class MissingIndianAPI:
    def __init__(self, cfg: Any) -> None:
        self.is_configured = False


def _write_map(cfg: Any) -> None:
    destination = Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet"
    destination.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "scrip_code": "500002",
                "nse_symbol": "ABB",
                "price_ticker": "ABB.NS",
                "company_name_bse": "ABB India Limited",
                "status": "ok",
            }
        ]
    ).to_parquet(destination, index=False)


def test_crosscheck_writes_percentage_summary_and_details(
    cfg: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    cfg = cfg.model_copy(
        update={
            "paths": cfg.paths.model_copy(update={"reports": tmp_path / "reports"}),
            "data": cfg.data.model_copy(update={"price_source": "yfinance"}),
            "prices": cfg.prices.model_copy(update={"crosscheck_tolerance_percent": 1.0}),
        }
    )
    _write_map(cfg)
    monkeypatch.setattr(price_crosscheck, "IndianAPIProvider", ConfiguredIndianAPI)
    monkeypatch.setattr(
        price_crosscheck,
        "create_price_provider",
        lambda _cfg, source: FakeProvider(0.0 if source == "yfinance" else 3.0),
    )

    result = run_price_crosscheck(cfg, sample=1, days=30)

    assert result.status == "COMPLETE"
    details = pd.read_csv(result.details_path)
    assert details["absolute_percent_difference"].tolist() == pytest.approx([300 / 103, 300 / 203])
    summary = result.summary_path.read_text(encoding="utf-8")
    assert "**Median absolute difference:** 2.195227%" in summary
    assert "**95th percentile absolute difference:** 2.840882%" in summary
    assert "**Tickers with any date over tolerance:** 500002" in summary


def test_bhavcopy_crosscheck_uses_saved_trading_sessions(
    cfg: Any, tmp_path: Path, monkeypatch: Any
) -> None:
    cfg = cfg.model_copy(
        update={
            "paths": cfg.paths.model_copy(update={"reports": tmp_path / "reports"}),
            "data": cfg.data.model_copy(update={"price_source": "yfinance"}),
        }
    )
    _write_map(cfg)
    calendar_path = Path(cfg.paths.data_interim) / "calendar" / "trading_days.parquet"
    calendar_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"date": [date(2026, 11, 27), date(2026, 11, 30)]}).to_parquet(
        calendar_path, index=False
    )
    monkeypatch.setattr(price_crosscheck, "IndianAPIProvider", ConfiguredIndianAPI)
    monkeypatch.setattr(
        price_crosscheck,
        "create_price_provider",
        lambda _cfg, source: FakeProvider(0.0 if source == "yfinance" else 3.0),
    )
    monkeypatch.setattr(
        price_crosscheck,
        "BSEBhavcopyProvider",
        lambda _cfg: FakeProvider(3.0),
    )

    result = run_price_crosscheck(cfg, sample=1, days=2, secondary="bse_bhavcopy")

    assert result.status == "COMPLETE"
    summary = result.summary_path.read_text(encoding="utf-8")
    assert "Secondary provider:** `bse_bhavcopy`" in summary
    assert "2 trading sessions" in summary


@pytest.mark.parametrize("price_source", ["yfinance", "indianapi"])
def test_crosscheck_missing_api_key_writes_blocked_report(
    cfg: Any, tmp_path: Path, monkeypatch: Any, price_source: str
) -> None:
    cfg = cfg.model_copy(
        update={
            "paths": cfg.paths.model_copy(update={"reports": tmp_path / "reports"}),
            "data": cfg.data.model_copy(update={"price_source": price_source}),
        }
    )
    monkeypatch.setattr(price_crosscheck, "IndianAPIProvider", MissingIndianAPI)

    result = run_price_crosscheck(cfg, sample=30, days=30)

    assert result.status == "BLOCKED"
    assert "INDIANAPI_KEY is missing" in result.summary_path.read_text(encoding="utf-8")
    assert pd.read_csv(result.details_path).empty


def test_prices_crosscheck_cli_help() -> None:
    result = CliRunner().invoke(app, ["prices", "crosscheck", "--help"])

    assert result.exit_code == 0
    assert "--sample" in result.stdout
    assert "--days" in result.stdout
    assert "--secondary" in result.stdout
