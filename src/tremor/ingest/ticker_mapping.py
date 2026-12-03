"""Map BSE companies to observed NSE/Yahoo tickers using exchange identity data.

Phase: 1 | Requirements: F3, F4, N1, N3, N7
In: dated BSE security master, NSE ``EQUITY_L.csv``, and saved Yahoo price evidence.
Out: immutable NSE master response and a complete, validated Parquet ticker map.
Rule: Prefer unique ISIN matches; use symbol matching only when BSE ISIN is missing.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from tremor.common.io import write_raw_json
from tremor.core.config import TremorConfig
from tremor.core.http_retry import track_request_retries
from tremor.core.logging import get_logger

log = get_logger(__name__)
NSE_FIELDS = ("SYMBOL", "NAME OF COMPANY", "SERIES", "ISIN NUMBER")
TICKER_MAP_COLUMNS = [
    "scrip_code",
    "isin",
    "bse_symbol",
    "nse_symbol",
    "price_ticker",
    "mapping_method",
    "company_name_bse",
    "company_name_nse",
    "name_match",
    "validated",
    "status",
    "no_price_source_reason",
    "price_exchange",
    "fetched_at",
]
_IST = ZoneInfo("Asia/Kolkata")
_RETRYABLE_ERRORS = (
    TimeoutError,
    ConnectionError,
    requests.exceptions.Timeout,
    requests.exceptions.ConnectionError,
)


class _Response(Protocol):
    content: bytes
    headers: Mapping[str, str]
    status_code: int

    def raise_for_status(self) -> None: ...


NSEGetter = Callable[..., _Response]


def _atomic_parquet(frame: pd.DataFrame, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".ticker-map-", suffix=".parquet", dir=destination.parent, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        frame.to_parquet(temporary_path, index=False)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def _cached_nse_csv(cfg: TremorConfig) -> Path | None:
    raw_dir = Path(cfg.paths.data_raw) / "master"
    for path in sorted(raw_dir.glob("EQUITY_L_*.csv"), key=lambda item: item.name, reverse=True):
        metadata_path = path.with_suffix(".json")
        if not metadata_path.exists():
            continue
        envelope = json.loads(metadata_path.read_text(encoding="utf-8"))
        parameters = envelope.get("request_params", {})
        if isinstance(parameters, dict) and parameters.get("url") == cfg.master.nse_equity_list_url:
            return path
    return None


@track_request_retries
def download_nse_equity_master(cfg: TremorConfig, *, getter: NSEGetter | None = None) -> Path:
    """Return a cached raw NSE equity list or fetch and immutably save a new response."""
    cached = _cached_nse_csv(cfg)
    if cached is not None:
        return cached

    raw_dir = Path(cfg.paths.data_raw) / "master"
    raw_dir.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": cfg.master.user_agent}
    request_params = {
        "method": "GET",
        "url": cfg.master.nse_equity_list_url,
        "headers": headers,
    }
    if cfg.data.request_delay_seconds:
        time.sleep(cfg.data.request_delay_seconds)
    http_get = getter or requests.get
    retrying = Retrying(
        retry=retry_if_exception_type(_RETRYABLE_ERRORS),
        wait=wait_exponential_jitter(
            initial=cfg.data.retry_initial_wait_seconds,
            max=cfg.data.retry_max_wait_seconds,
            jitter=cfg.data.retry_jitter_seconds,
        ),
        stop=stop_after_attempt(cfg.data.max_retries + 1),
        reraise=True,
    )
    response: _Response | requests.Response | None = None
    for attempt in retrying:
        with attempt:
            candidate = http_get(
                cfg.master.nse_equity_list_url,
                headers=headers,
                timeout=cfg.data.request_timeout_seconds,
            )
            candidate.raise_for_status()
            response = candidate
    if response is None:
        raise RuntimeError("NSE equity master request completed without a response")

    fetched_at = datetime.now(_IST)
    stamp = fetched_at.strftime("%Y%m%dT%H%M%S%f%z")
    destination = raw_dir / f"EQUITY_L_{stamp}.csv"
    payload = response.content
    digest = hashlib.sha256(payload).hexdigest()
    with tempfile.NamedTemporaryFile(
        mode="wb", prefix=".nse-master-", suffix=".tmp", dir=raw_dir, delete=False
    ) as temporary:
        temporary_path = Path(temporary.name)
        temporary.write(payload)
        temporary.flush()
        os.fsync(temporary.fileno())
    try:
        os.link(temporary_path, destination)
    finally:
        temporary_path.unlink(missing_ok=True)
    response_headers = {
        key: response.headers[key]
        for key in ("Content-Type", "ETag", "Last-Modified")
        if key in response.headers
    }
    write_raw_json(
        destination.with_suffix(".json"),
        {
            "response_file": destination.name,
            "sha256": digest,
            "bytes": len(payload),
            "http_status": response.status_code,
            "response_headers": response_headers,
        },
        request_params,
        fetched_at=fetched_at,
    )
    log.info(
        "Saved immutable NSE equity master response",
        extra={
            "ctx": {
                "rows_bytes": len(payload),
                "sha256": digest,
                "raw_file": str(destination),
                "fetched_at": fetched_at.isoformat(),
            }
        },
    )
    return destination


def _read_nse_equity_master(path: Path) -> pd.DataFrame:
    """Parse only field names observed in the saved NSE ``EQUITY_L.csv`` response."""
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    frame.columns = [str(column).strip() for column in frame.columns]
    missing = [field for field in NSE_FIELDS if field not in frame.columns]
    if missing:
        raise ValueError(f"NSE equity master is missing observed fields: {missing}")
    for field in NSE_FIELDS:
        frame[field] = frame[field].astype(str).str.strip()
    return frame


def _text(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    result = str(value).strip()
    return result if result and result.casefold() != "nan" else None


def name_similarity(left: str | None, right: str | None) -> float | None:
    """Return a case- and punctuation-normalized sequence similarity in [0, 1]."""
    if left is None or right is None:
        return None
    normalized_left = "".join(re.findall(r"[a-z0-9]+", left.casefold()))
    normalized_right = "".join(re.findall(r"[a-z0-9]+", right.casefold()))
    if not normalized_left or not normalized_right:
        return None
    return difflib.SequenceMatcher(None, normalized_left, normalized_right, autojunk=False).ratio()


def _saved_bo_codes(cfg: TremorConfig) -> set[str]:
    root = Path(cfg.paths.data_interim) / "prices"
    result: set[str] = set()
    for partition in root.glob("ticker=*/year=*/part.parquet"):
        frame = pd.read_parquet(partition, columns=["ticker", "price_ticker", "price_exchange"])
        if frame.empty:
            continue
        valid = frame["price_exchange"].astype(str).eq("BSE") & frame["price_ticker"].astype(
            str
        ).str.endswith(cfg.prices.bse_suffix)
        result.update(frame.loc[valid, "ticker"].astype(str))
    return result


def _unique_candidate(frame: pd.DataFrame) -> dict[str, str] | None:
    candidates = frame.loc[:, list(NSE_FIELDS)].drop_duplicates(
        ["SYMBOL", "NAME OF COMPANY", "ISIN NUMBER"]
    )
    if len(candidates) != 1:
        return None
    return {field: str(candidates.iloc[0][field]) for field in NSE_FIELDS}


def build_ticker_map(
    cfg: TremorConfig,
    companies: pd.DataFrame,
    *,
    nse_csv_path: Path | None = None,
    persist: bool = True,
) -> pd.DataFrame:
    """Build and atomically replace the complete ticker map for the supplied BSE companies.

    Exact, unique ISIN matches take precedence. Existing, successfully stored BSE Yahoo bars may
    use the scrip-code ticker. Symbol matching is allowed only when the BSE ISIN is missing and
    the normalized company names meet the configured similarity threshold.
    """
    required = {"scrip_code", "symbol", "company_name", "isin"}
    if not required.issubset(companies.columns):
        raise ValueError(
            f"BSE company rows are missing fields: {sorted(required - set(companies))}"
        )
    if companies["scrip_code"].astype(str).duplicated().any():
        raise ValueError("BSE company rows must contain one row per scrip_code")
    nse_path = nse_csv_path or download_nse_equity_master(cfg)
    nse = _read_nse_equity_master(nse_path)
    bse_codes_with_prices = _saved_bo_codes(cfg)
    fetched_at = datetime.now(_IST)
    rows: list[dict[str, object]] = []

    for company in companies.to_dict("records"):
        code = str(company["scrip_code"])
        isin = _text(company["isin"])
        bse_symbol = _text(company["symbol"])
        bse_name = _text(company["company_name"])
        if isin is None:
            isin_matches = nse.iloc[0:0]
        else:
            isin_matches = nse.loc[nse["ISIN NUMBER"].str.casefold() == isin.casefold()]
        candidate = _unique_candidate(isin_matches) if not isin_matches.empty else None
        nse_symbol: str | None = None
        nse_name: str | None = None
        price_ticker: str | None = None
        price_exchange: str | None = None
        method = "none"
        validated = False
        similarity: float | None = None
        reason: str | None = None

        if candidate is not None:
            nse_symbol = candidate["SYMBOL"]
            nse_name = candidate["NAME OF COMPANY"]
            similarity = name_similarity(bse_name, nse_name)
            price_ticker = f"{nse_symbol}{cfg.prices.nse_suffix}"
            price_exchange = "NSE"
            method = "isin_nse"
            validated = True
        elif code in bse_codes_with_prices:
            price_ticker = f"{code}{cfg.prices.bse_suffix}"
            price_exchange = "BSE"
            method = "bo_scrip"
            validated = True
            if not isin_matches.empty:
                reason = (
                    "ISIN matches multiple distinct NSE equity identities; using stored BSE bars"
                )
        elif isin is None:
            symbol_matches = (
                nse.loc[nse["SYMBOL"].str.casefold() == (bse_symbol or "").casefold()]
                if bse_symbol
                else nse.iloc[0:0]
            )
            symbol_candidate = (
                _unique_candidate(symbol_matches) if not symbol_matches.empty else None
            )
            if symbol_candidate is not None:
                nse_symbol = symbol_candidate["SYMBOL"]
                nse_name = symbol_candidate["NAME OF COMPANY"]
                similarity = name_similarity(bse_name, nse_name)
                if (
                    similarity is not None
                    and similarity >= cfg.master.symbol_fallback_min_name_similarity
                ):
                    price_ticker = f"{nse_symbol}{cfg.prices.nse_suffix}"
                    price_exchange = "NSE"
                    method = "symbol_fallback"
                    validated = True
                else:
                    reason = (
                        "Symbol candidate failed name_match threshold "
                        f"{cfg.master.symbol_fallback_min_name_similarity:.2f}"
                    )
            elif not symbol_matches.empty:
                reason = "Multiple NSE symbol candidates; cannot validate symbol fallback"
            else:
                reason = "BSE ISIN is missing and no matching NSE symbol was found"
        elif not isin_matches.empty:
            reason = "ISIN maps to multiple distinct NSE identities; no stored BSE bars"
        else:
            reason = "BSE ISIN is not present in the NSE equity master; no stored BSE bars"

        status = "ok" if price_ticker is not None else "no_price_source"
        rows.append(
            {
                "scrip_code": code,
                "isin": isin,
                "bse_symbol": bse_symbol,
                "nse_symbol": nse_symbol,
                "price_ticker": price_ticker,
                "mapping_method": method,
                "company_name_bse": bse_name,
                "company_name_nse": nse_name,
                "name_match": similarity,
                "validated": validated,
                "status": status,
                "no_price_source_reason": reason if status == "no_price_source" else None,
                "price_exchange": price_exchange,
                "fetched_at": fetched_at,
            }
        )

    result = pd.DataFrame.from_records(rows, columns=TICKER_MAP_COLUMNS)
    destination = Path(cfg.paths.data_interim) / "master" / "ticker_map.parquet"
    if persist:
        _atomic_parquet(result, destination)
    methods = Counter(result["mapping_method"].astype(str))
    reasons = Counter(result.loc[result["status"] == "no_price_source", "no_price_source_reason"])
    log.info(
        "Rebuilt BSE-to-NSE Yahoo ticker map",
        extra={
            "ctx": {
                "companies": len(result),
                "mapping_methods": dict(methods),
                "no_price_source": int((result["status"] == "no_price_source").sum()),
                "no_price_source_reasons": dict(reasons),
                "nse_raw_file": str(nse_path),
                "path": str(destination),
            }
        },
    )
    return result


def build_latest_ticker_map(cfg: TremorConfig) -> pd.DataFrame:
    """Map the latest saved BSE master snapshot and persist its coverage."""
    master_path = Path(cfg.paths.data_interim) / "master" / "securities.parquet"
    if not master_path.exists():
        raise FileNotFoundError("Run ingest master before building the ticker map")
    master = pd.read_parquet(master_path)
    if not {"scrip_code", "snapshot_date"}.issubset(master.columns):
        raise ValueError("Saved BSE master is missing scrip_code or snapshot_date")
    snapshots = pd.to_datetime(master["snapshot_date"], errors="raise")
    if snapshots.empty:
        raise ValueError("Saved BSE master contains no security rows")
    latest = snapshots.max()
    companies = master.loc[snapshots.eq(latest)].copy()
    return build_ticker_map(cfg, companies)
