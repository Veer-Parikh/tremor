"""Yahoo Finance daily price provider (Phase 1, F3, N3, N7).

In: Yahoo-compatible tickers and inclusive date ranges.
Out: Standard daily OHLCV bars, plus separately exposed splits and dividends.
Rule: Save every Yahoo response immutably and never enable automatic adjustment.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from tremor.common.io import write_raw_json
from tremor.core.config import TremorConfig
from tremor.core.http_retry import track_request_retries
from tremor.core.logging import get_logger
from tremor.ingest.providers.base import DAILY_PRICE_COLUMNS

log = get_logger(__name__)
YAHOO_FIELDS = ("Open", "High", "Low", "Close", "Adj Close", "Volume")
ACTION_COLUMNS = ["ex_date", "action_type", "value"]
_RETRYABLE_ERRORS = (
    TimeoutError,
    ConnectionError,
    requests.exceptions.Timeout,
    requests.exceptions.ConnectionError,
)
YahooDownloader = Callable[..., pd.DataFrame]


class _RateLimiter:
    def __init__(self, delay_seconds: float) -> None:
        self.delay_seconds = delay_seconds
        self.last_started: float | None = None

    def call(self, operation: YahooDownloader, **params: Any) -> pd.DataFrame:
        if self.last_started is not None:
            remaining = self.delay_seconds - (time.monotonic() - self.last_started)
            if remaining > 0:
                time.sleep(remaining)
        self.last_started = time.monotonic()
        return operation(**params)


def _default_downloader(**params: Any) -> pd.DataFrame:
    import yfinance as yf

    result = yf.download(**params)
    if not isinstance(result, pd.DataFrame):
        raise TypeError("yfinance.download must return a pandas DataFrame")
    return result


def _persist_raw_batch(
    cfg: TremorConfig,
    response: pd.DataFrame,
    request_params: dict[str, Any],
    fetched_at: datetime,
) -> Path:
    payload = response.to_csv(lineterminator="\n").encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()
    stamp = fetched_at.strftime("%Y%m%dT%H%M%S%f%z")
    raw_dir = Path(cfg.paths.data_raw) / "prices_yfinance"
    raw_dir.mkdir(parents=True, exist_ok=True)
    csv_path = raw_dir / f"batch_{stamp}_{digest}.csv"
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".batch-", suffix=".tmp", dir=raw_dir, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
        temporary.write(payload)
        temporary.flush()
        os.fsync(temporary.fileno())
    try:
        os.link(temporary_path, csv_path)
    finally:
        temporary_path.unlink(missing_ok=True)
    write_raw_json(
        csv_path.with_suffix(".json"),
        {
            "response_file": csv_path.name,
            "sha256": digest,
            "rows": len(response),
            "columns": [
                list(column) if isinstance(column, tuple) else str(column)
                for column in response.columns
            ],
        },
        request_params,
        fetched_at=fetched_at,
    )
    return csv_path


def _extract_ticker_frame(
    response: pd.DataFrame, price_ticker: str, requested_count: int
) -> pd.DataFrame:
    if response.empty:
        return pd.DataFrame()
    if isinstance(response.columns, pd.MultiIndex):
        for level in range(response.columns.nlevels):
            values = response.columns.get_level_values(level)
            if price_ticker in values:
                selected = response.xs(price_ticker, axis=1, level=level, drop_level=True)
                if isinstance(selected.columns, pd.MultiIndex):
                    raise ValueError(f"Unexpected Yahoo column levels for {price_ticker}")
                return selected
        return pd.DataFrame()
    if requested_count == 1:
        return response
    raise ValueError("Yahoo returned flat columns for a multi-ticker download")


def _date_from_yahoo_index(value: Any, timezone: ZoneInfo) -> date:
    timestamp = pd.Timestamp(value)
    if pd.isna(timestamp):
        raise ValueError("Yahoo price index contains an invalid date")
    if timestamp.tzinfo is not None:
        timestamp = timestamp.tz_convert(timezone)
    return cast(date, timestamp.date())


def _normalize_ticker_data(
    response: pd.DataFrame,
    price_ticker: str,
    requested_count: int,
    timezone: ZoneInfo,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    ticker_frame = _extract_ticker_frame(response, price_ticker, requested_count)
    if ticker_frame.empty:
        return (
            pd.DataFrame(columns=DAILY_PRICE_COLUMNS),
            pd.DataFrame(columns=ACTION_COLUMNS),
        )
    missing = [field for field in YAHOO_FIELDS if field not in ticker_frame.columns]
    if missing:
        raise ValueError(f"Yahoo response for {price_ticker} is missing observed fields: {missing}")

    dividend_values = ticker_frame.get("Dividends", pd.Series(0.0, index=ticker_frame.index))
    split_values = ticker_frame.get("Stock Splits", pd.Series(0.0, index=ticker_frame.index))
    price_rows: list[dict[str, Any]] = []
    action_rows: list[dict[str, Any]] = []
    for position, (index, row) in enumerate(ticker_frame.iterrows()):
        day = _date_from_yahoo_index(index, timezone)
        if all(pd.isna(row[field]) for field in YAHOO_FIELDS):
            continue
        price_rows.append(
            {
                "date": day,
                "open": pd.to_numeric(row["Open"], errors="coerce"),
                "high": pd.to_numeric(row["High"], errors="coerce"),
                "low": pd.to_numeric(row["Low"], errors="coerce"),
                "close": pd.to_numeric(row["Close"], errors="coerce"),
                "adj_close": pd.to_numeric(row["Adj Close"], errors="coerce"),
                "volume": pd.to_numeric(row["Volume"], errors="coerce"),
            }
        )
        for field, action_type in (("Dividends", "dividend"), ("Stock Splits", "split")):
            values = dividend_values if field == "Dividends" else split_values
            value = pd.to_numeric(values.iloc[position], errors="coerce")
            if pd.notna(value) and value > 0:
                action_rows.append(
                    {"ex_date": day, "action_type": action_type, "value": float(value)}
                )
    return (
        pd.DataFrame.from_records(price_rows, columns=DAILY_PRICE_COLUMNS),
        pd.DataFrame.from_records(action_rows, columns=ACTION_COLUMNS),
    )


class YFinanceProvider:
    """Fetch and normalize Yahoo bars while retaining the legacy batch behavior."""

    name = "yfinance"

    def __init__(
        self,
        cfg: TremorConfig,
        *,
        downloader: YahooDownloader | None = None,
    ) -> None:
        self.cfg = cfg
        self.downloader = downloader or _default_downloader
        self.rate_limiter = _RateLimiter(cfg.data.request_delay_seconds)
        self._actions: dict[str, pd.DataFrame] = {}
        self.resume_backfill = False
        self.last_fetched_at: datetime | None = None

    def _cached_batch(self, params: dict[str, Any]) -> tuple[pd.DataFrame, datetime] | None:
        raw = self.cfg.paths.data_raw / "prices_yfinance"
        for sidecar in sorted(raw.glob("batch_*.json"), reverse=True):
            try:
                metadata = json.loads(sidecar.read_text(encoding="utf-8"))
                if metadata["request_params"] != params:
                    continue
                response = metadata["response"]
                columns = response["columns"]
                payload = (raw / Path(response["response_file"]).name).read_bytes()
                if not columns or hashlib.sha256(payload).hexdigest() != response["sha256"]:
                    continue
                levels = len(columns[0]) if isinstance(columns[0], list) else 1
                header = list(range(levels)) if levels > 1 else 0
                frame = pd.read_csv(BytesIO(payload), header=header, index_col=0)
                tickers: list[str] = params["tickers"]
                for ticker in tickers:
                    series = _extract_ticker_frame(frame, ticker, len(tickers))
                    if "Close" not in series or not series["Close"].notna().any():
                        break
                else:
                    return frame, datetime.fromisoformat(metadata["fetched_at"])
            except (OSError, KeyError, ValueError, TypeError):
                log.warning(
                    "Unreadable Yahoo batch cache", extra={"ctx": {"sidecar": str(sidecar)}}
                )
        return None

    @track_request_retries
    def _download_batch(
        self, tickers: list[str], start: date, end: date
    ) -> tuple[pd.DataFrame, datetime]:
        request_params: dict[str, Any] = {
            "tickers": tickers,
            "start": start.isoformat(),
            "end": (end + timedelta(days=1)).isoformat(),
            "auto_adjust": False,
            "actions": True,
            "progress": False,
            "threads": False,
            "group_by": "ticker",
        }
        if self.resume_backfill:
            cached = self._cached_batch(request_params)
            if cached is not None:
                log.info("Reused historical Yahoo batch", extra={"ctx": {"tickers": tickers}})
                return cached
        retrying = Retrying(
            retry=retry_if_exception_type(_RETRYABLE_ERRORS),
            wait=wait_exponential_jitter(
                initial=self.cfg.data.retry_initial_wait_seconds,
                max=self.cfg.data.retry_max_wait_seconds,
                jitter=self.cfg.data.retry_jitter_seconds,
            ),
            stop=stop_after_attempt(self.cfg.data.max_retries + 1),
            reraise=True,
        )
        try:
            for attempt in retrying:
                with attempt:
                    response = self.rate_limiter.call(self.downloader, **request_params)
                    if not isinstance(response, pd.DataFrame):
                        raise TypeError("Yahoo downloader must return a pandas DataFrame")
        except _RETRYABLE_ERRORS as error:
            log.error(
                "Yahoo batch failed after configured retries",
                extra={"ctx": {"tickers": tickers, "error": str(error)}},
            )
            return pd.DataFrame(), datetime.now(ZoneInfo(self.cfg.market.timezone))

        fetched_at = datetime.now(ZoneInfo(self.cfg.market.timezone))
        raw_path = _persist_raw_batch(self.cfg, response, request_params, fetched_at)
        log.info(
            "Saved raw Yahoo price batch",
            extra={"ctx": {"tickers": tickers, "rows": len(response), "raw_file": str(raw_path)}},
        )
        return response, fetched_at

    def get_daily_prices_batch(
        self, tickers: list[str], start: date, end: date
    ) -> dict[str, pd.DataFrame]:
        """Download a serial Yahoo batch and return normalized bars by Yahoo ticker."""
        for ticker in tickers:
            self._actions.pop(ticker, None)
        response, self.last_fetched_at = self._download_batch(tickers, start, end)
        timezone = ZoneInfo(self.cfg.market.timezone)
        prices: dict[str, pd.DataFrame] = {}
        for ticker in tickers:
            bars, actions = _normalize_ticker_data(response, ticker, len(tickers), timezone)
            prices[ticker] = bars
            self._actions[ticker] = actions
        return prices

    def get_daily_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        """Return one ticker's standard daily OHLCV series."""
        return self.get_daily_prices_batch([ticker], start, end)[ticker]

    def pop_actions(self, ticker: str) -> pd.DataFrame:
        """Return and clear split/dividend rows fetched with the most recent batch."""
        return self._actions.pop(ticker, pd.DataFrame(columns=ACTION_COLUMNS))
