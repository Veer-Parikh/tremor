"""Network-free tests for ISIN-based NSE ticker mapping."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests

from tremor.core.config import TremorConfig
from tremor.ingest.ticker_mapping import (
    build_latest_ticker_map,
    build_ticker_map,
    download_nse_equity_master,
)

_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "nse_equity_master_sample.csv"


def _company(
    *,
    code: str = "500002",
    symbol: str = "ABB",
    name: str = "ABB India Limited",
    isin: str | None = "INE117A01022",
) -> dict[str, Any]:
    return {
        "scrip_code": code,
        "symbol": symbol,
        "company_name": name,
        "isin": isin,
        "snapshot_date": date(2026, 12, 1),
    }


def _fast_cfg(cfg: TremorConfig) -> TremorConfig:
    data = cfg.data.model_copy(
        update={
            "request_delay_seconds": 0.0,
            "max_retries": 0,
            "retry_initial_wait_seconds": 0.0,
            "retry_jitter_seconds": 0.0,
        }
    )
    return cfg.model_copy(update={"data": data})


def test_unique_isin_match_maps_the_nse_symbol(cfg) -> None:  # type: ignore[no-untyped-def]
    mapping = build_ticker_map(
        cfg,
        pd.DataFrame([_company()]),
        nse_csv_path=_FIXTURE,
    )

    row = mapping.iloc[0]
    assert row["nse_symbol"] == "ABB"
    assert row["price_ticker"] == "ABB.NS"
    assert row["mapping_method"] == "isin_nse"
    assert row["name_match"] == 1.0
    assert row["validated"]
    assert row["status"] == "ok"


def test_latest_master_mapping_uses_latest_snapshot_and_persists(cfg, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    master_path = Path(cfg.paths.data_interim) / "master" / "securities.parquet"
    master_path.parent.mkdir(parents=True, exist_ok=True)
    older = _company()
    older["snapshot_date"] = date(2026, 11, 30)
    latest = _company(code="500003", symbol="ABB")
    latest["snapshot_date"] = date(2026, 12, 1)
    pd.DataFrame([older, latest]).to_parquet(master_path, index=False)
    monkeypatch.setattr(
        "tremor.ingest.ticker_mapping.download_nse_equity_master",
        lambda _cfg: _FIXTURE,
    )

    mapping = build_latest_ticker_map(cfg)

    assert mapping["scrip_code"].tolist() == ["500003"]
    assert mapping.iloc[0]["mapping_method"] == "isin_nse"
    assert (master_path.parent / "ticker_map.parquet").exists()


def test_symbol_fallback_requires_missing_isin_and_name_match(cfg) -> None:  # type: ignore[no-untyped-def]
    company = _company(
        code="500004",
        symbol="ABBOTINDIA",
        name="Abbott India Limited",
        isin=None,
    )
    mapping = build_ticker_map(
        cfg,
        pd.DataFrame([company]),
        nse_csv_path=_FIXTURE,
    )

    row = mapping.iloc[0]
    assert row["mapping_method"] == "symbol_fallback"
    assert row["nse_symbol"] == "ABBOTINDIA"
    assert row["price_ticker"] == "ABBOTINDIA.NS"
    assert row["validated"]


def test_present_unmatched_isin_never_uses_symbol_fallback(cfg) -> None:  # type: ignore[no-untyped-def]
    company = _company(
        code="500005",
        symbol="ABBOTINDIA",
        name="Abbott India Limited",
        isin="INE000X01000",
    )
    mapping = build_ticker_map(
        cfg,
        pd.DataFrame([company]),
        nse_csv_path=_FIXTURE,
    )

    row = mapping.iloc[0]
    assert row["mapping_method"] == "none"
    assert row["price_ticker"] is None
    assert row["status"] == "no_price_source"
    assert "ISIN" in row["no_price_source_reason"]


def test_full_master_mapping_can_be_built_without_replacing_active_ticker_map(
    cfg,
) -> None:  # type: ignore[no-untyped-def]
    destination = Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet"
    destination.parent.mkdir(parents=True, exist_ok=True)
    original = pd.DataFrame([{"scrip_code": "existing"}])
    original.to_parquet(destination, index=False)

    mapped = build_ticker_map(
        cfg,
        pd.DataFrame([_company()]),
        nse_csv_path=_FIXTURE,
        persist=False,
    )

    assert mapped.iloc[0]["mapping_method"] == "isin_nse"
    assert pd.read_parquet(destination).equals(original)


def test_symbol_fallback_rejects_a_name_mismatch(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = cfg.model_copy(
        update={
            "master": cfg.master.model_copy(update={"symbol_fallback_min_name_similarity": 0.9})
        }
    )
    company = _company(
        code="500006",
        symbol="ABBOTINDIA",
        name="Unrelated Company",
        isin=None,
    )
    row = build_ticker_map(
        cfg,
        pd.DataFrame([company]),
        nse_csv_path=_FIXTURE,
    ).iloc[0]

    assert row["mapping_method"] == "none"
    assert not row["validated"]
    assert row["status"] == "no_price_source"
    assert "name_match threshold" in row["no_price_source_reason"]


def test_saved_bse_bars_allow_bo_scrip_mapping(cfg) -> None:  # type: ignore[no-untyped-def]
    code = "500007"
    partition = (
        Path(cfg.paths.data_interim) / "prices" / f"ticker={code}" / "year=2026" / "part.parquet"
    )
    partition.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "ticker": [code],
            "price_ticker": [f"{code}.BO"],
            "price_exchange": ["BSE"],
        }
    ).to_parquet(partition, index=False)
    company = _company(
        code=code,
        symbol="UNLISTED",
        name="No NSE Listing Limited",
        isin="INE000Z01000",
    )

    row = build_ticker_map(
        cfg,
        pd.DataFrame([company]),
        nse_csv_path=_FIXTURE,
    ).iloc[0]

    assert row["mapping_method"] == "bo_scrip"
    assert row["price_ticker"] == f"{code}.BO"
    assert row["validated"]


def test_nse_master_download_is_cached_and_has_fetch_metadata(
    cfg, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    calls = 0

    class FakeResponse:
        def __init__(self) -> None:
            self.content = _FIXTURE.read_bytes()
            self.headers = {"Content-Type": "text/csv", "ETag": "fixture-tag"}
            self.status_code = 200

        def raise_for_status(self) -> None:
            return None

    def fake_get(*args: object, **kwargs: object) -> FakeResponse:
        nonlocal calls
        calls += 1
        assert args == (cfg.master.nse_equity_list_url,)
        assert kwargs["headers"] == {"User-Agent": cfg.master.user_agent}
        return FakeResponse()

    monkeypatch.setattr("tremor.ingest.ticker_mapping.requests.get", fake_get)
    first = download_nse_equity_master(cfg)
    second = download_nse_equity_master(cfg)

    assert first == second
    assert calls == 1
    metadata = json.loads(first.with_suffix(".json").read_text(encoding="utf-8"))
    assert metadata["request_params"]["url"] == cfg.master.nse_equity_list_url
    assert metadata["fetched_at"].endswith("+05:30")
    assert metadata["response"]["http_status"] == 200


def test_nse_master_http_errors_are_not_silently_accepted(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)

    class FailedResponse:
        def __init__(self) -> None:
            self.content = b""
            self.headers: dict[str, str] = {}
            self.status_code = 403

        def raise_for_status(self) -> None:
            raise requests.HTTPError("403 Forbidden")

    with pytest.raises(requests.HTTPError, match="403"):
        download_nse_equity_master(cfg, getter=lambda _url, **_: FailedResponse())
