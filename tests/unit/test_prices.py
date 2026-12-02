"""Network-free tests for Yahoo normalization, fallback, refreshes, and BSE index prices."""

from __future__ import annotations

import hashlib
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from tremor.common.io import write_raw_json
from tremor.core.config import TremorConfig
from tremor.ingest.master import MASTER_COLUMNS
from tremor.ingest.prices import (
    PRICE_COLUMNS,
    _extract_ticker_frame,
    _save_calendar,
    collect_bse_index_prices,
    collect_prices,
)
from tremor.ingest.ticker_mapping import build_ticker_map

FIELDS = [
    "Open",
    "High",
    "Low",
    "Close",
    "Adj Close",
    "Volume",
    "Dividends",
    "Stock Splits",
]


def _price_frame(
    tickers: list[str], values: dict[str, dict[str, list[float]]], days: list[str]
) -> pd.DataFrame:
    columns = pd.MultiIndex.from_product([tickers, FIELDS], names=["Ticker", "Price"])
    data: dict[tuple[str, str], list[float]] = {}
    for ticker in tickers:
        ticker_values = values.get(ticker, {})
        for field in FIELDS:
            data[(ticker, field)] = ticker_values.get(field, [np.nan] * len(days))
    frame = pd.DataFrame(data, index=pd.to_datetime(days))
    frame.columns = columns
    return frame


def _bars() -> dict[str, list[float]]:
    return {
        "Open": [100.0, 102.0],
        "High": [103.0, 105.0],
        "Low": [99.0, 101.0],
        "Close": [102.0, 104.0],
        "Adj Close": [101.0, 103.0],
        "Volume": [1000.0, 1200.0],
        "Dividends": [0.0, 1.25],
        "Stock Splits": [0.0, 0.0],
    }


def _write_master(cfg: TremorConfig, rows: list[dict[str, Any]]) -> None:
    destination = Path(cfg.paths.data_interim) / "master" / "securities.parquet"
    destination.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame.from_records(rows, columns=MASTER_COLUMNS)
    frame.to_parquet(destination, index=False)
    announcement_path = (
        Path(cfg.paths.data_interim) / "announcements" / "month=2026-11" / "part.parquet"
    )
    announcement_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"scrip_code": [row["scrip_code"] for row in rows]}).to_parquet(
        announcement_path, index=False
    )


def _master_row(
    code: str = "500002",
    symbol: str = "ABB",
    isin: str = "INE117A01022",
) -> dict[str, Any]:
    return {
        "scrip_code": code,
        "symbol": symbol,
        "company_name": "ABB India Limited",
        "isin": isin,
        "industry": None,
        "market_cap": 100.0,
        "group": "A",
        "status": "Active",
        "snapshot_date": date(2026, 12, 1),
        "fetched_at": pd.Timestamp("2026-12-01T10:00:00+05:30"),
        "raw_file": "data/raw/bse_master/snapshot_date=2026-12-01/securities.json",
    }


def _fast_cfg(cfg: TremorConfig) -> TremorConfig:
    data = cfg.data.model_copy(
        update={
            "request_delay_seconds": 0.0,
            "max_retries": 0,
            "retry_initial_wait_seconds": 0.0,
            "retry_jitter_seconds": 0.0,
            "batch_size": 2,
        }
    )
    market = cfg.market.model_copy(update={"benchmarks": []})
    cfg = cfg.model_copy(update={"data": data, "market": market})
    raw_dir = Path(cfg.paths.data_raw) / "master"
    raw_dir.mkdir(parents=True, exist_ok=True)
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "nse_equity_master_sample.csv"
    target = raw_dir / "EQUITY_L_fixture.csv"
    shutil.copyfile(fixture, target)
    write_raw_json(
        target.with_suffix(".json"),
        {"response_file": target.name, "sha256": hashlib.sha256(target.read_bytes()).hexdigest()},
        {"method": "GET", "url": cfg.master.nse_equity_list_url},
    )
    return cfg


def test_extract_multiindex_ticker_on_either_column_level() -> None:
    data = pd.DataFrame(
        [[100.0, 101.0], [102.0, 103.0]],
        index=pd.to_datetime(["2026-01-01", "2026-01-02"]),
        columns=pd.MultiIndex.from_tuples([("Open", "500002.BO"), ("Close", "500002.BO")]),
    )
    extracted = _extract_ticker_frame(data, "500002.BO", requested_count=2)
    assert extracted.columns.tolist() == ["Open", "Close"]
    assert extracted.iloc[0].tolist() == [100.0, 101.0]


def test_price_collection_uses_isin_mapped_nse_symbol_and_keeps_both_closes(
    cfg,
) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    _write_master(cfg, [_master_row()])
    calls: list[dict[str, Any]] = []

    def downloader(**params: Any) -> pd.DataFrame:
        calls.append(params)
        ticker = params["tickers"][0]
        values = {ticker: _bars()} if ticker == "ABB.NS" else {}
        return _price_frame(params["tickers"], values, ["2026-11-27", "2026-11-30"])

    prices = collect_prices(
        cfg,
        tickers=None,
        start=date(2026, 11, 27),
        end=date(2026, 11, 30),
        downloader=downloader,
        limit=1,
        include_benchmarks=False,
    )
    assert list(prices.columns) == PRICE_COLUMNS
    assert prices["ticker"].unique().tolist() == ["500002"]
    assert prices["close"].tolist() == [102.0, 104.0]
    assert prices["adj_close"].tolist() == [101.0, 103.0]
    assert calls[0]["tickers"] == ["ABB.NS"]
    assert calls[0]["auto_adjust"] is False
    assert calls[0]["actions"] is True
    assert calls[0]["end"] == "2026-12-01"

    ticker_map = pd.read_parquet(Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet")
    assert ticker_map.iloc[0]["price_ticker"] == "ABB.NS"
    assert ticker_map.iloc[0]["price_exchange"] == "NSE"
    assert ticker_map.iloc[0]["nse_symbol"] == "ABB"
    assert ticker_map.iloc[0]["mapping_method"] == "isin_nse"
    assert ticker_map.iloc[0]["validated"]
    actions = pd.read_parquet(
        Path(cfg.paths.data_interim) / "corporate_actions" / "yfinance_actions.parquet"
    )
    assert actions.iloc[0]["action_type"] == "dividend"
    raw_batches = list((Path(cfg.paths.data_raw) / "prices_yfinance").glob("*.csv"))
    assert len(raw_batches) == 1
    assert raw_batches[0].with_suffix(".json").exists()


def test_incremental_price_collection_preserves_full_master_ticker_map(
    cfg,
) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    _write_master(cfg, [_master_row()])
    fixture_path = Path(cfg.paths.data_raw) / "master" / "EQUITY_L_fixture.csv"
    original_map = build_ticker_map(
        cfg,
        pd.DataFrame([_master_row(), _master_row(code="500003")]),
        nse_csv_path=fixture_path,
    )
    assert len(original_map) == 2

    def downloader(**params: Any) -> pd.DataFrame:
        ticker = params["tickers"][0]
        values = {ticker: _bars()} if ticker == "ABB.NS" else {}
        return _price_frame(params["tickers"], values, ["2026-11-27", "2026-11-30"])

    collect_prices(
        cfg,
        start=date(2026, 11, 27),
        end=date(2026, 11, 30),
        downloader=downloader,
        limit=1,
        include_benchmarks=False,
    )

    saved = pd.read_parquet(Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet")
    assert set(saved["scrip_code"]) == {"500002", "500003"}


def test_backfill_prices_ignore_saved_latest_date(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    _write_master(cfg, [_master_row()])
    stored = (
        Path(cfg.paths.data_interim) / "prices" / "ticker=500002" / "year=2026" / "part.parquet"
    )
    stored.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "date": date(2026, 11, 30),
                "ticker": "500002",
                "open": 100.0,
                "high": 103.0,
                "low": 99.0,
                "close": 102.0,
                "adj_close": 101.0,
                "volume": 1000.0,
                "price_ticker": "ABB.NS",
                "price_exchange": "NSE",
                "source": "yfinance",
                "fetched_at": pd.Timestamp("2026-11-30T16:00:00+05:30"),
            }
        ],
        columns=PRICE_COLUMNS,
    ).to_parquet(stored, index=False)
    calls: list[dict[str, Any]] = []

    def downloader(**params: Any) -> pd.DataFrame:
        calls.append(params)
        ticker = params["tickers"][0]
        values = {ticker: _bars()} if ticker == "ABB.NS" else {}
        return _price_frame(params["tickers"], values, ["2026-11-27", "2026-11-30"])

    collect_prices(
        cfg,
        start=date(2026, 11, 27),
        end=date(2026, 11, 30),
        downloader=downloader,
        include_benchmarks=False,
        mode="backfill",
    )

    assert calls[0]["start"] == "2026-11-27"


def test_missing_tickers_are_retried_at_end(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    _write_master(cfg, [_master_row()])
    calls: list[str] = []

    def downloader(**params: Any) -> pd.DataFrame:
        ticker = params["tickers"][0]
        calls.append(ticker)
        values = {ticker: _bars()} if len(calls) == 4 else {}
        return _price_frame(params["tickers"], values, ["2026-11-27", "2026-11-30"])

    collect_prices(
        cfg,
        ["500002"],
        date(2026, 11, 27),
        date(2026, 11, 30),
        downloader=downloader,
        include_benchmarks=False,
    )
    assert calls == ["ABB.NS", "500002.BO", "ABB.NS", "500002.BO"]
    ticker_map = pd.read_parquet(Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet")
    assert ticker_map.iloc[0]["price_ticker"] == "500002.BO"
    assert ticker_map.iloc[0]["mapping_method"] == "bo_scrip"


def test_no_price_source_is_retained_with_a_reason(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    _write_master(
        cfg,
        [_master_row(code="500008", symbol="UNLISTED", isin="INE000Z01000")],
    )

    def downloader(**params: Any) -> pd.DataFrame:
        return _price_frame(params["tickers"], {}, ["2026-11-27"])

    collect_prices(
        cfg,
        ["500008"],
        date(2026, 11, 27),
        date(2026, 11, 27),
        downloader=downloader,
        include_benchmarks=False,
    )
    ticker_map = pd.read_parquet(Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet")

    assert len(ticker_map) == 1
    assert ticker_map.iloc[0]["mapping_method"] == "none"
    assert ticker_map.iloc[0]["status"] == "no_price_source"
    assert "Yahoo returned no price rows" in ticker_map.iloc[0]["no_price_source_reason"]


def test_transient_yahoo_connection_is_retried(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    data = cfg.data.model_copy(
        update={
            "request_delay_seconds": 0.0,
            "max_retries": 1,
            "retry_initial_wait_seconds": 0.0,
            "retry_jitter_seconds": 0.0,
            "batch_size": 2,
        }
    )
    cfg = cfg.model_copy(
        update={
            "data": data,
            "market": cfg.market.model_copy(update={"benchmarks": []}),
        }
    )
    _write_master(cfg, [_master_row()])
    calls = 0

    def downloader(**params: Any) -> pd.DataFrame:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionError("simulated temporary failure")
        ticker = params["tickers"][0]
        return _price_frame([ticker], {ticker: _bars()}, ["2026-11-27", "2026-11-30"])

    result = collect_prices(
        cfg,
        ["500002"],
        date(2026, 11, 27),
        date(2026, 11, 30),
        downloader=downloader,
        include_benchmarks=False,
    )
    assert calls == 2
    assert len(result) == 2


def test_incremental_prices_refresh_five_day_overlap(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    _write_master(cfg, [_master_row()])
    old_dir = Path(cfg.paths.data_interim) / "prices" / "ticker=500002" / "year=2026"
    old_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "date": [date(2026, 1, 10)],
            "ticker": ["500002"],
            "open": [100.0],
            "high": [101.0],
            "low": [99.0],
            "close": [100.0],
            "adj_close": [100.0],
            "volume": [1000.0],
            "price_ticker": ["500002.BO"],
            "price_exchange": ["BSE"],
            "source": ["yfinance"],
            "fetched_at": [pd.Timestamp("2026-01-10T18:00:00+05:30")],
        }
    ).to_parquet(old_dir / "part.parquet", index=False)
    requested_starts: list[str] = []

    def downloader(**params: Any) -> pd.DataFrame:
        requested_starts.append(params["start"])
        return _price_frame(
            params["tickers"], {params["tickers"][0]: _bars()}, ["2026-01-20", "2026-01-21"]
        )

    collect_prices(
        cfg,
        ["500002"],
        date(2026, 1, 1),
        date(2026, 1, 31),
        downloader=downloader,
        include_benchmarks=False,
    )
    assert requested_starts == ["2026-01-05"]


def test_recent_split_forces_full_history_download(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    _write_master(cfg, [_master_row()])
    old_dir = Path(cfg.paths.data_interim) / "prices" / "ticker=500002" / "year=2026"
    old_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "date": [date(2026, 1, 10)],
            "ticker": ["500002"],
            "open": [100.0],
            "high": [101.0],
            "low": [99.0],
            "close": [100.0],
            "adj_close": [100.0],
            "volume": [1000.0],
            "price_ticker": ["500002.BO"],
            "price_exchange": ["BSE"],
            "source": ["yfinance"],
            "fetched_at": [pd.Timestamp("2026-01-10T18:00:00+05:30")],
        }
    ).to_parquet(old_dir / "part.parquet", index=False)
    actions_path = Path(cfg.paths.data_interim) / "corporate_actions" / "bse_actions.parquet"
    actions_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "scrip_code": ["500002"],
            "ex_date": [date(2026, 1, 28)],
            "action_type": ["split"],
            "purpose": ["Stock Split"],
        }
    ).to_parquet(actions_path, index=False)
    requested_starts: list[str] = []

    def downloader(**params: Any) -> pd.DataFrame:
        requested_starts.append(params["start"])
        return _price_frame(
            params["tickers"], {params["tickers"][0]: _bars()}, ["2026-01-20", "2026-01-21"]
        )

    collect_prices(
        cfg,
        ["500002"],
        date(2025, 1, 1),
        date(2026, 1, 31),
        downloader=downloader,
        include_benchmarks=False,
    )
    assert requested_starts == ["2025-01-01"]


def test_benchmark_rows_build_trading_calendar(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    _write_master(cfg, [_master_row()])
    cfg = cfg.model_copy(
        update={"market": cfg.market.model_copy(update={"benchmark": "^NSEI", "benchmarks": []})}
    )

    def downloader(**params: Any) -> pd.DataFrame:
        tickers = params["tickers"]
        return _price_frame(
            tickers,
            {ticker: _bars() for ticker in tickers},
            ["2026-11-27", "2026-11-30"],
        )

    prices = collect_prices(
        cfg,
        ["500002"],
        date(2026, 11, 27),
        date(2026, 11, 30),
        downloader=downloader,
    )
    assert set(prices["ticker"]) == {"500002", "^NSEI"}
    calendar = pd.read_parquet(Path(cfg.paths.data_interim) / "calendar" / "trading_days.parquet")
    assert calendar["date"].tolist() == [date(2026, 11, 27), date(2026, 11, 30)]


def test_calendar_unions_bse_archive_and_nsei_excluding_current_day(
    cfg,
) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    archive_dir = (
        Path(cfg.paths.data_raw)
        / "bse_index"
        / "index=SENSEX"
        / "from=2026-01-14"
        / "to=2026-01-18"
    )
    archive_dir.mkdir(parents=True, exist_ok=True)
    (archive_dir / "SENSEX.csv").write_text(
        "Date,Open,High,Low,Close\n"
        "14-January-2026,100,101,99,100\n"
        "18-January-2026,101,102,100,101\n",
        encoding="utf-8",
    )
    nsei_path = (
        Path(cfg.paths.data_interim) / "prices" / "ticker=%5ENSEI" / "year=2026" / "part.parquet"
    )
    nsei_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "date": [
                date(2026, 1, 14),
                date(2026, 1, 15),
                date(2026, 1, 16),
                date(2026, 1, 20),
            ]
        }
    ).to_parquet(
        nsei_path,
        index=False,
    )

    calendar = _save_calendar(cfg, current_day=date(2026, 1, 20))

    assert calendar["date"].tolist() == [
        date(2026, 1, 14),
        date(2026, 1, 15),
        date(2026, 1, 16),
        date(2026, 1, 18),
    ]


class FakeIndexBSE:
    def __init__(self) -> None:
        self.index_calls = 0

    def __enter__(self) -> FakeIndexBSE:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def announcements(self, **_: object) -> dict[str, Any]:
        raise AssertionError("not used")

    def listSecurities(self, **_: Any) -> list[dict[str, Any]]:  # noqa: N802
        raise AssertionError("not used")

    def actions(self, **_: Any) -> list[dict[str, Any]]:
        raise AssertionError("not used")

    def fetchIndexNames(self) -> dict[str, Any]:  # noqa: N802
        self.index_calls += 1
        return {"Table": [{"Indx_cd": "SENSEX", "shortalias": "BSE SENSEX"}]}

    def fetchHistoricalIndexData(  # noqa: N802
        self, index: str, from_date: date, to_date: date, **kwargs: Any
    ) -> Path:
        folder = Path(kwargs["folder"])
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{index}_history.csv"
        path.write_text(
            "Date,Open,High,Low,Close\n1-December-2025,100,105,98,102\n",
            encoding="utf-8",
        )
        return path


def test_bse_historical_index_csv_uses_observed_columns(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    fake = FakeIndexBSE()
    result = collect_bse_index_prices(
        cfg,
        "SENSEX",
        date(2025, 12, 1),
        date(2025, 12, 1),
        client_factory=lambda **_: fake,
    )
    assert len(result) == 1
    assert result.iloc[0]["ticker"] == "BSE:SENSEX"
    assert result.iloc[0]["close"] == 102.0
    assert pd.isna(result.iloc[0]["adj_close"])
    assert fake.index_calls == 1
