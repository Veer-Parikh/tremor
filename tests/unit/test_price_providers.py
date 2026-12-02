"""Network-free tests for the provider contracts and documented IndianAPI response mapping."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

from tremor.ingest.providers import create_price_provider
from tremor.ingest.providers.base import DAILY_PRICE_COLUMNS, PriceProvider
from tremor.ingest.providers.indianapi_provider import (
    IndianAPIProvider,
    _period_for_start,
    load_indianapi_key,
    parse_historical_prices,
)
from tremor.ingest.providers.yfinance_provider import YFinanceProvider

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "indianapi_historical_sample.json"


def _sample_payload() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class FakeResponse:
    def __init__(self, status_code: int, payload: dict[str, Any] | str) -> None:
        self.status_code = status_code
        self.content = (
            json.dumps(payload, separators=(",", ":")).encode()
            if isinstance(payload, dict)
            else payload.encode()
        )
        self.headers = {"Content-Type": "application/json", "X-RateLimit-Remaining": "499"}
        self._payload = payload

    def json(self) -> dict[str, Any]:
        if not isinstance(self._payload, dict):
            raise ValueError("not JSON")
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            response = requests.Response()
            response.status_code = self.status_code
            raise requests.HTTPError(f"HTTP {self.status_code}", response=response)


class FakeSession:
    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = responses
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        return self.responses.pop(0)


def _fast_cfg(cfg: Any) -> Any:
    return cfg.model_copy(
        update={
            "data": cfg.data.model_copy(
                update={
                    "request_delay_seconds": 0.0,
                    "max_retries": 0,
                    "retry_initial_wait_seconds": 0.0,
                    "retry_max_wait_seconds": 0.01,
                    "retry_jitter_seconds": 0.0,
                }
            )
        }
    )


def test_yfinance_provider_implements_standard_interface(cfg: Any) -> None:
    provider = YFinanceProvider(cfg, downloader=lambda **_: pd.DataFrame())

    assert isinstance(provider, PriceProvider)
    assert DAILY_PRICE_COLUMNS == [
        "date",
        "open",
        "high",
        "low",
        "close",
        "adj_close",
        "volume",
    ]


def test_yahoo_historical_batch_reuses_verified_raw_response(cfg: Any) -> None:
    cfg = _fast_cfg(cfg)
    fields = ["Open", "High", "Low", "Close", "Adj Close", "Volume", "Stock Splits"]
    columns = pd.MultiIndex.from_product([["ONE.NS", "TWO.NS"], fields])
    frame = pd.DataFrame(
        [[100, 102, 99, 101, 100, 1000, 2] * 2],
        index=pd.DatetimeIndex(["2026-11-27"], name="Date"),
        columns=columns,
    )
    day = date(2026, 11, 27)
    first = YFinanceProvider(cfg, downloader=lambda **_: frame)
    first.resume_backfill = True
    first_bars = first.get_daily_prices_batch(["ONE.NS", "TWO.NS"], day, day)

    def forbidden(**_: Any) -> pd.DataFrame:
        raise AssertionError("Cached historical batch must not download")

    resumed = YFinanceProvider(cfg, downloader=forbidden)
    resumed.resume_backfill = True
    resumed_bars = resumed.get_daily_prices_batch(["ONE.NS", "TWO.NS"], day, day)
    assert resumed.last_fetched_at == first.last_fetched_at
    for ticker in first_bars:
        pd.testing.assert_frame_equal(first_bars[ticker], resumed_bars[ticker])
        pd.testing.assert_frame_equal(first.pop_actions(ticker), resumed.pop_actions(ticker))


def test_provider_factory_selects_indianapi_from_config(cfg: Any) -> None:
    cfg = cfg.model_copy(update={"data": cfg.data.model_copy(update={"price_source": "indianapi"})})

    assert isinstance(create_price_provider(cfg), IndianAPIProvider)


def test_indianapi_documented_datasets_map_price_and_volume_only() -> None:
    bars = parse_historical_prices(_sample_payload(), date(2026, 11, 27), date(2026, 11, 30))

    assert bars.columns.tolist() == DAILY_PRICE_COLUMNS
    assert bars["date"].tolist() == [date(2026, 11, 27), date(2026, 11, 30)]
    assert bars["close"].tolist() == [250.0, 252.5]
    assert bars["volume"].tolist() == [100000.0, 120000.0]
    assert bars[["open", "high", "low", "adj_close"]].isna().all().all()


def test_indianapi_rejects_weekly_or_ambiguous_price_sets() -> None:
    weekly = _sample_payload()
    weekly["datasets"][0]["meta"]["is_weekly"] = True
    with pytest.raises(ValueError, match="daily observations"):
        parse_historical_prices(weekly, date(2026, 11, 27), date(2026, 11, 30))

    duplicate = _sample_payload()
    duplicate["datasets"].append(duplicate["datasets"][0])
    with pytest.raises(ValueError, match="2 Price datasets"):
        parse_historical_prices(duplicate, date(2026, 11, 27), date(2026, 11, 30))


def test_indianapi_request_uses_documented_auth_and_params_and_saves_verbatim(
    cfg: Any, tmp_path: Path
) -> None:
    cfg = _fast_cfg(cfg)
    body = FIXTURE.read_bytes()
    response = FakeResponse(200, _sample_payload())
    response.content = body
    session = FakeSession([response])
    provider = IndianAPIProvider(
        cfg,
        api_key="unit-test-key",
        session=session,  # type: ignore[arg-type]
        raw_directory=tmp_path / "raw",
        sleep=lambda _: None,
    )

    payload, raw_path, fetched_at, headers = provider.request_historical_data(
        "TCS", period="1m", filter_name="price"
    )

    assert "datasets" in payload
    assert raw_path.read_bytes() == body
    assert session.calls[0]["url"] == "https://stock.indianapi.in/historical_data"
    assert session.calls[0]["params"] == {
        "stock_name": "TCS",
        "period": "1m",
        "filter": "price",
    }
    assert session.calls[0]["headers"]["X-API-Key"] == "unit-test-key"
    assert session.calls[0]["headers"]["User-Agent"] == cfg.master.user_agent
    assert headers["X-RateLimit-Remaining"] == "499"
    metadata = json.loads(raw_path.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert metadata["response"]["sha256"]
    assert metadata["request_params"]["period"] == "1m"
    assert metadata["fetched_at"] == fetched_at.isoformat()


def test_indianapi_429_saves_response_and_surfaces_limit(cfg: Any, tmp_path: Path) -> None:
    provider = IndianAPIProvider(
        _fast_cfg(cfg),
        api_key="unit-test-key",
        session=FakeSession([FakeResponse(429, "rate limited")]),  # type: ignore[arg-type]
        raw_directory=tmp_path / "raw",
        sleep=lambda _: None,
    )

    with pytest.raises(requests.HTTPError, match="HTTP 429"):
        provider.request_historical_data("TCS", period="1m")

    raw_files = [
        path for path in (tmp_path / "raw").glob("*.json") if not path.name.endswith(".meta.json")
    ]
    assert len(raw_files) == 1
    assert raw_files[0].read_text(encoding="utf-8") == "rate limited"


def test_indianapi_key_loads_from_dotenv_without_printing(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("INDIANAPI_KEY='secret-test-value'\n", encoding="utf-8")

    assert load_indianapi_key(env_file) == "secret-test-value"


def test_period_selection_uses_documented_api_values() -> None:
    today = date(2026, 12, 1)

    assert _period_for_start(date(2026, 11, 2), today) == "1m"
    assert _period_for_start(date(2026, 8, 1), today) == "6m"
    assert _period_for_start(date(2022, 1, 1), today) == "5yr"
    assert _period_for_start(date(2010, 1, 1), today) == "max"
