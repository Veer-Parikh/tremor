"""IndianAPI.in historical price provider (Phase 1, F3, N3, N7).

In: An NSE symbol (or company name), date range and a key stored in ``.env``.
Out: Standard daily price columns where undocumented OHLC fields remain null.
Rule: Use only the documented historical endpoint and preserve its raw response.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import time
from collections.abc import Callable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import quote
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from dotenv import dotenv_values
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from tremor.common.io import write_raw_json
from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.ingest.providers.base import DAILY_PRICE_COLUMNS

log = get_logger(__name__)
IndianAPIPeriod = Literal["1m", "6m", "1yr", "3yr", "5yr", "10yr", "max"]
_RETRYABLE_ERRORS = (requests.exceptions.Timeout, requests.exceptions.ConnectionError)
_EMPTY_BARS = pd.DataFrame(columns=DAILY_PRICE_COLUMNS)


def load_indianapi_key(env_file: Path = Path(".env")) -> str | None:
    """Read the key from the process environment or the ignored project ``.env`` file."""
    env_key = os.environ.get("INDIANAPI_KEY")
    if env_key and env_key.strip():
        return env_key.strip()
    file_key = dotenv_values(env_file).get("INDIANAPI_KEY")
    return file_key.strip() if isinstance(file_key, str) and file_key.strip() else None


def _period_for_start(start: date, today: date) -> IndianAPIPeriod:
    """Choose the smallest documented period that reaches the requested start date."""
    for period, offset in (
        ("1m", pd.DateOffset(months=1)),
        ("6m", pd.DateOffset(months=6)),
        ("1yr", pd.DateOffset(years=1)),
        ("3yr", pd.DateOffset(years=3)),
        ("5yr", pd.DateOffset(years=5)),
        ("10yr", pd.DateOffset(years=10)),
    ):
        earliest = cast(date, (pd.Timestamp(today) - offset).date())
        if start >= earliest:
            return cast(IndianAPIPeriod, period)
    return "max"


def parse_historical_prices(
    payload: Mapping[str, Any],
    start: date,
    end: date,
) -> pd.DataFrame:
    """Map documented Price and Volume datasets without inferring unavailable OHLC fields."""
    datasets = payload.get("datasets")
    if not isinstance(datasets, list):
        raise ValueError("IndianAPI historical response is missing its documented datasets list")
    price_sets = [
        item
        for item in datasets
        if isinstance(item, dict) and str(item.get("metric", "")).casefold() == "price"
    ]
    if len(price_sets) != 1:
        raise ValueError(
            f"IndianAPI historical response has {len(price_sets)} Price datasets; "
            "expected exactly one"
        )
    price_set = price_sets[0]
    metadata = price_set.get("meta")
    if not isinstance(metadata, dict) or metadata.get("is_weekly") is not False:
        raise ValueError(
            "IndianAPI did not confirm daily observations with documented meta.is_weekly=false"
        )

    volume_sets = [
        item
        for item in datasets
        if isinstance(item, dict) and str(item.get("metric", "")).casefold() == "volume"
    ]
    if len(volume_sets) > 1:
        raise ValueError("IndianAPI historical response has ambiguous Volume datasets")
    volume_by_date: dict[date, float] = {}
    if volume_sets:
        volume_values = volume_sets[0].get("values")
        if not isinstance(volume_values, list):
            raise ValueError("IndianAPI Volume dataset is missing its documented values list")
        for entry in volume_values:
            day, value = _parse_value_pair(entry, "Volume")
            volume_by_date[day] = value

    price_values = price_set.get("values")
    if not isinstance(price_values, list):
        raise ValueError("IndianAPI Price dataset is missing its documented values list")
    rows: list[dict[str, Any]] = []
    seen_dates: set[date] = set()
    for entry in price_values:
        day, close = _parse_value_pair(entry, "Price")
        if day in seen_dates:
            raise ValueError(f"IndianAPI Price dataset repeats date {day.isoformat()}")
        seen_dates.add(day)
        if start <= day <= end:
            rows.append(
                {
                    "date": day,
                    "open": float("nan"),
                    "high": float("nan"),
                    "low": float("nan"),
                    "close": close,
                    "adj_close": float("nan"),
                    "volume": volume_by_date.get(day, float("nan")),
                }
            )
    return pd.DataFrame.from_records(rows, columns=DAILY_PRICE_COLUMNS)


def _parse_value_pair(value: Any, metric: str) -> tuple[date, float]:
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        raise ValueError(f"IndianAPI {metric} observation must be a [date, value] pair")
    raw_day, raw_value = value[0], value[1]
    if not isinstance(raw_day, str):
        raise ValueError(f"IndianAPI {metric} observation date must be a string")
    try:
        day = date.fromisoformat(raw_day)
        numeric_value = float(raw_value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid IndianAPI {metric} observation: {value!r}") from error
    return day, numeric_value


class IndianAPIProvider:
    """Fetch documented IndianAPI historical Price/Volume series."""

    name = "indianapi"

    def __init__(
        self,
        cfg: TremorConfig,
        *,
        api_key: str | None = None,
        session: requests.Session | None = None,
        env_file: Path = Path(".env"),
        raw_directory: Path | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.cfg = cfg
        self.api_key = (
            api_key.strip() if api_key and api_key.strip() else load_indianapi_key(env_file)
        )
        self.session = session or requests.Session()
        self.raw_directory = raw_directory or Path(cfg.paths.data_raw) / "prices_indianapi"
        self.sleep = sleep
        self._last_request_started: float | None = None

    @property
    def is_configured(self) -> bool:
        """Whether an API key is available without disclosing its value."""
        return bool(self.api_key)

    def request_historical_data(
        self,
        ticker: str,
        *,
        period: IndianAPIPeriod,
        filter_name: str | None = None,
    ) -> tuple[dict[str, Any], Path, datetime, dict[str, str]]:
        """Request and persist one raw official historical response."""
        if not self.api_key:
            raise RuntimeError(
                "IndianAPI credentials are unavailable; set INDIANAPI_KEY in .env or "
                "the process environment"
            )
        if self._last_request_started is not None:
            remaining = self.cfg.data.request_delay_seconds - (
                time.monotonic() - self._last_request_started
            )
            if remaining > 0:
                self.sleep(remaining)
        self._last_request_started = time.monotonic()

        params = {
            "stock_name": ticker,
            "period": period,
            "filter": filter_name or self.cfg.prices.indianapi_filter,
        }
        url = f"{self.cfg.prices.indianapi_base_url.rstrip('/')}/historical_data"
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
        response: requests.Response | None = None
        for attempt in retrying:
            with attempt:
                response = self.session.get(
                    url,
                    params=params,
                    headers={
                        "X-API-Key": self.api_key,
                        "Accept": "application/json",
                        "User-Agent": self.cfg.master.user_agent,
                    },
                    timeout=self.cfg.data.request_timeout_seconds,
                )
        if response is None:
            raise RuntimeError("IndianAPI request completed without an HTTP response")

        fetched_at = datetime.now(ZoneInfo(self.cfg.market.timezone))
        raw_path, response_headers = self._save_raw_response(
            response.content, ticker, params, response.status_code, response.headers, fetched_at
        )
        if response.status_code == 429:
            raise requests.HTTPError(
                f"IndianAPI rate limited the request (HTTP 429); raw response: {raw_path}",
                response=response,
            )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("IndianAPI historical endpoint returned a non-object JSON response")
        if "error" in payload:
            raise ValueError(f"IndianAPI historical endpoint returned an error: {payload['error']}")
        return payload, raw_path, fetched_at, response_headers

    def get_daily_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        """Return the documented daily Price/Volume values in the standard bar schema."""
        if end < start:
            raise ValueError("end must not be before start")
        today = datetime.now(ZoneInfo(self.cfg.market.timezone)).date()
        period = _period_for_start(start, today)
        payload, _, _, _ = self.request_historical_data(ticker, period=period)
        return parse_historical_prices(payload, start, end)

    def get_daily_prices_for_period(
        self, ticker: str, start: date, end: date, period: IndianAPIPeriod
    ) -> tuple[pd.DataFrame, Path, datetime, dict[str, str]]:
        """Fetch an explicit documented period for the diagnostic probe."""
        payload, raw_path, fetched_at, headers = self.request_historical_data(ticker, period=period)
        return parse_historical_prices(payload, start, end), raw_path, fetched_at, headers

    def _save_raw_response(
        self,
        body: bytes,
        ticker: str,
        params: dict[str, str],
        status_code: int,
        headers: Mapping[str, str],
        fetched_at: datetime,
    ) -> tuple[Path, dict[str, str]]:
        digest = hashlib.sha256(body).hexdigest()
        stamp = fetched_at.strftime("%Y%m%dT%H%M%S%f%z")
        self.raw_directory.mkdir(parents=True, exist_ok=True)
        raw_path = self.raw_directory / f"indianapi_{quote(ticker, safe='')}_{stamp}_{digest}.json"
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix=".indianapi-", suffix=".tmp", dir=self.raw_directory, delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(body)
            temporary.flush()
            os.fsync(temporary.fileno())
        try:
            os.link(temporary_path, raw_path)
        finally:
            temporary_path.unlink(missing_ok=True)

        recorded_headers = {
            key: value
            for key, value in headers.items()
            if key.casefold() in {"content-type", "date", "retry-after"}
            or "rate" in key.casefold()
            or "quota" in key.casefold()
        }
        write_raw_json(
            raw_path.with_suffix(".meta.json"),
            {
                "response_file": raw_path.name,
                "sha256": digest,
                "status_code": status_code,
                "response_headers": recorded_headers,
            },
            {
                "method": "GET",
                "url": f"{self.cfg.prices.indianapi_base_url}/historical_data",
                **params,
            },
            fetched_at=fetched_at,
        )
        log.info(
            "Saved raw IndianAPI historical response",
            extra={
                "ctx": {
                    "ticker": ticker,
                    "status_code": status_code,
                    "raw_file": str(raw_path),
                    "sha256": digest,
                }
            },
        )
        return raw_path, recorded_headers
