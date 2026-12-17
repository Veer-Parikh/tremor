"""Collect NSE filing shares and current sector snapshots.

Phase: 1 | Requirements: F4, N1, N3, N4
In: validated BSE/NSE identities and NSE response snapshots.
Out: versioned share counts and current sector classifications in interim Parquet.
Rule: preserve raw responses, record filing availability and distinguish current taxonomy.
"""

from __future__ import annotations

import hashlib
import json
import time
from base64 import b64decode, b64encode
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlparse
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import pandas as pd
import requests
from tenacity import Retrying, retry_if_exception, stop_after_attempt, wait_exponential_jitter

from tremor.common.io import read_state, write_raw_json, write_state
from tremor.core.cancellation import check_cancelled
from tremor.core.config import TremorConfig
from tremor.core.http_retry import is_transient_http_error, track_request_retries
from tremor.core.logging import get_logger
from tremor.ingest.universe import (
    _atomic_parquet,
    _read_ticker_map,
    build_in_universe_announcements,
)

log = get_logger(__name__)
IST = ZoneInfo("Asia/Kolkata")
NSE = "https://www.nseindia.com/api"
NSE_TOTAL_MARKET = "https://nsearchives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv"
ARCHIVE_HOSTS = {"nsearchives.nseindia.in", "nsearchives.nseindia.com"}
NO_LABEL = {"", "-", "NA", "NOT AVAILABLE"}


@dataclass(frozen=True)
class SectorSnapshot:
    sector: str
    industry: str | None
    sector_source: str
    snapshot_date: date


def sector_at(scrip_code: str, on: date, sectors: pd.DataFrame) -> SectorSnapshot | None:
    """Use a previously dated NSE snapshot when possible, otherwise the current label."""
    if sectors.empty:
        return None
    rows = sectors.loc[
        sectors["scrip_code"].astype(str).eq(scrip_code) & sectors["sector"].notna()
    ].sort_values("snapshot_date")
    if rows.empty:
        return None
    dated = rows.loc[pd.to_datetime(rows["snapshot_date"]).dt.date.le(on)]
    selected = (dated if not dated.empty else rows).iloc[-1]
    return SectorSnapshot(
        str(selected["sector"]),
        None if pd.isna(selected["industry"]) else str(selected["industry"]),
        "current_snapshot",
        pd.Timestamp(selected["snapshot_date"]).date(),
    )


def fundamental_companies(cfg: TremorConfig) -> pd.DataFrame:
    checkpoint = cfg.paths.artifacts / "universe_checkpoint.parquet"
    mapping = _read_ticker_map(cfg)
    view_path = cfg.paths.data_interim / "announcements" / "in_universe.parquet"
    if view_path.exists():
        view = pd.read_parquet(view_path)
    elif checkpoint.exists():
        return pd.read_parquet(checkpoint)
    else:
        view = build_in_universe_announcements(cfg, ticker_map=mapping, persist=False)
    return (
        view[["scrip_code"]]
        .drop_duplicates()
        .assign(scrip_code=lambda rows: rows.scrip_code.astype(str))
        .merge(
            mapping[["scrip_code", "nse_symbol"]].assign(
                scrip_code=lambda rows: rows.scrip_code.astype(str)
            ),
            on="scrip_code",
            how="left",
            validate="one_to_one",
        )
    )


def fundamentals_coverage(cfg: TremorConfig, companies: pd.DataFrame | None = None) -> list[str]:
    """Summarize the current cohort with saved records only."""
    try:
        companies = fundamental_companies(cfg) if companies is None else companies
    except (FileNotFoundError, ValueError) as exc:
        return [f"Fundamentals: saved universe unavailable ({exc})."]
    codes = set(companies["scrip_code"].astype(str))
    shares_path = cfg.paths.data_interim / "shares_outstanding" / "part.parquet"
    sector_path = cfg.paths.data_interim / "sector" / "part.parquet"
    shares = pd.read_parquet(shares_path) if shares_path.exists() else pd.DataFrame()
    sector = pd.read_parquet(sector_path) if sector_path.exists() else pd.DataFrame()
    quarters = set(
        pd.date_range(cfg.fundamentals.shares_start_date, cfg.data.end_date, freq="QE").date
    )
    listing_files = sorted((cfg.paths.data_raw / "master").glob("EQUITY_L_*.csv"))
    listed: dict[str, date] = {}
    if listing_files:
        listing = pd.read_csv(listing_files[-1], dtype=str)
        listing.columns = listing.columns.str.strip()
        if {"SYMBOL", "DATE OF LISTING"}.issubset(listing.columns):
            listing["listing_date"] = pd.to_datetime(
                listing["DATE OF LISTING"], format="%d-%b-%Y", errors="coerce"
            ).dt.date
            listed = (
                listing.dropna(subset=["listing_date"])
                .set_index("SYMBOL")["listing_date"]
                .to_dict()
            )
    eligible = {
        (str(row.scrip_code), quarter)
        for row in companies.itertuples()
        for quarter in quarters
        if quarter >= listed.get(str(row.nse_symbol), cfg.fundamentals.shares_start_date)
    }
    expected = len(eligible)
    covered = set()
    sector_covered = set()
    present = 0
    distribution: dict[str, int] = {}
    if not shares.empty:
        shares = shares.loc[shares["scrip_code"].astype(str).isin(codes)].assign(
            quarter_end=lambda rows: pd.to_datetime(rows["quarter_end"]).dt.date
        )
        start_of_day = datetime.combine(cfg.data.end_date, datetime.min.time(), tzinfo=IST)
        available = shares.loc[pd.to_datetime(shares["known_on"], utc=True).lt(start_of_day)]
        covered = set(available["scrip_code"].astype(str))
        present = len(
            eligible.intersection(
                available[["scrip_code", "quarter_end"]].itertuples(index=False, name=None)
            )
        )
        latest = available.groupby("scrip_code")["quarter_end"].max()
        ages = (pd.Timestamp(cfg.data.end_date) - pd.to_datetime(latest)).dt.days
        stale = cfg.fundamentals.stale_share_days
        distribution = (
            {
                "0-90": int(ages.le(90).sum()),
                f"91-{stale}": int(ages.gt(90).mul(ages.le(stale)).sum()),
                f">{stale}": int(ages.gt(stale).sum()),
            }
            if stale >= 90
            else {"fresh": int(ages.le(stale).sum()), "stale": int(ages.gt(stale).sum())}
        )
    if not sector.empty:
        latest_sector = sector.sort_values("snapshot_date").drop_duplicates(
            "scrip_code", keep="last"
        )
        sector_covered = (
            set(latest_sector.loc[latest_sector["sector"].notna(), "scrip_code"].astype(str))
            & codes
        )
    missing = expected - present
    return [
        f"Fundamentals: shares {len(covered):,}/{len(codes):,} as of start of {cfg.data.end_date}; current NSE sector {len(sector_covered):,}/{len(codes):,}.",
        f"Missing company-quarters: {missing:,}/{expected:,} ({missing / expected if expected else 0:.1%}); "
        "known pre-listing quarters excluded.",
        f"Share age (days from last known quarter end): {distribution}; no filing: {len(codes - covered):,}.",
        f"Codes with no saved sector: {', '.join(sorted(codes - sector_covered)) or 'none'}.",
    ]


def _filing_publication(row: Mapping[str, Any]) -> datetime | None:
    timestamps = [
        pd.to_datetime(str(row[key]).strip(), dayfirst=True).to_pydatetime()
        for key in ("submissionDate", "broadcastDate", "revisionDate")
        if row.get(key) and str(row[key]).strip() != "-"
    ]
    return max(
        (
            stamp.replace(tzinfo=IST) if stamp.tzinfo is None else stamp.astimezone(IST)
            for stamp in timestamps
        ),
        default=None,
    )


def filing_dates(row: Mapping[str, Any], grace_days: int) -> tuple[date, datetime, str]:
    value = row.get("date")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("NSE index has no reporting date")
    quarter = datetime.strptime(value.strip(), "%d-%b-%Y").date()
    known = _filing_publication(row)
    if known is not None:
        return quarter, known, "filing_timestamp"
    return (
        quarter,
        datetime.combine(quarter + timedelta(days=grace_days), datetime.min.time(), tzinfo=IST),
        "quarter_end_plus_21d",
    )


def _reported_xbrl_date(payload: bytes) -> date:
    dates = {
        date.fromisoformat(node.text.strip())
        for node in ElementTree.fromstring(payload).iter()
        if node.tag.rsplit("}", 1)[-1] == "DateOfReport" and node.text and node.text.strip()
    }
    if len(dates) != 1:
        raise ValueError("XBRL must contain one unambiguous DateOfReport")
    return next(iter(dates))


def parse_share_total(payload: bytes) -> int:
    """Read the observed issuer-wide share total and check its equity components."""
    tags = {
        "NumberOfShares",
        "NumberOfFullyPaidUpEquityShares",
        "NumberOfPartlyPaidUpEquityShares",
        "NumberOfSharesUnderlyingOutstandingDepositoryReceipts",
    }
    totals: dict[str, int] = {}
    for node in ElementTree.fromstring(payload).iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag not in tags or node.get("contextRef") not in {
            "ShareholdingPatternI",
            "ShareholdingPattern_ContextI",
        }:
            continue
        if tag in totals:
            raise ValueError(f"Multiple issuer totals for {tag}")
        totals[tag] = int((node.text or "").strip())
    count = totals.get("NumberOfShares", 0)
    if (
        count <= 0
        or totals.get("NumberOfFullyPaidUpEquityShares", 0) <= 0
        or totals.get("NumberOfPartlyPaidUpEquityShares", 0)
        or sum(value for tag, value in totals.items() if tag != "NumberOfShares") != count
    ):
        raise ValueError("Unverified aggregate share count or unsupported partly-paid share class")
    return count


def filing_cache_key(url: str, known_on: datetime) -> str:
    """Keep a revision with the same URL from reusing a previous version's XML."""
    return hashlib.sha256(f"{url}\n{known_on.isoformat()}".encode()).hexdigest()


class NSECache:
    """Cache immutable responses and pace requests to NSE endpoints."""

    def __init__(self, cfg: TremorConfig) -> None:
        self.cfg = cfg
        self.session = requests.Session()
        self.session.headers.update(
            {"User-Agent": cfg.master.user_agent, "Referer": "https://www.nseindia.com/"}
        )
        self.last_request: float | None = None

    @track_request_retries
    def get(self, url: str, destination: Path) -> bytes:
        if destination.is_file():
            envelope = json.loads(destination.read_text(encoding="utf-8"))
            body = envelope["response"]
            if "body_base64" in body:
                return b64decode(body["body_base64"])
            return str(body["body"]).encode("utf-8")
        options = self.cfg.data
        retry = Retrying(
            retry=retry_if_exception(is_transient_http_error),
            stop=stop_after_attempt(options.max_retries + 1),
            wait=wait_exponential_jitter(
                initial=options.retry_initial_wait_seconds,
                max=options.retry_max_wait_seconds,
                jitter=options.retry_jitter_seconds,
            ),
            reraise=True,
        )
        response = retry(self._request, url)
        write_raw_json(
            destination,
            {"body_base64": b64encode(response.content).decode("ascii")},
            {"url": url},
            fetched_at=datetime.now(IST),
        )
        return response.content

    def _request(self, url: str) -> requests.Response:
        if self.last_request is not None:
            time.sleep(
                max(0, self.cfg.data.request_delay_seconds - (time.monotonic() - self.last_request))
            )
        self.last_request = time.monotonic()
        response = self.session.get(url, timeout=self.cfg.data.request_timeout_seconds)
        response.raise_for_status()
        return response


def collect_shares(
    cfg: TremorConfig, companies: Iterable[tuple[str, str]], *, snapshot: date, cache: NSECache
) -> pd.DataFrame:
    """Collect and merge available filing versions, resuming unfinished symbols and XMLs."""
    directory = cfg.paths.data_interim / "shares_outstanding"
    destination = directory / "part.parquet"
    columns = [
        "scrip_code",
        "nse_symbol",
        "quarter_end",
        "known_on",
        "known_on_source",
        "shares",
        "shares_source",
        "source",
        "filing_id",
        "fetched_at",
        "status",
        "url",
        "unavailable_reason",
    ]
    frame = pd.read_parquet(destination) if destination.exists() else pd.DataFrame(columns=columns)
    known_dtype = pd.DatetimeTZDtype(unit="us", tz=IST)
    if not frame.empty:
        frame["known_on"] = pd.to_datetime(frame["known_on"], utc=True).astype(known_dtype)
        frame["fetched_at"] = pd.to_datetime(frame["fetched_at"], utc=True)
        if "status" not in frame:
            frame["status"] = "fetched"
    state_path = (
        cfg.paths.artifacts
        / "state"
        / "shares_outstanding"
        / f"{cfg.fundamentals.shares_start_date}_{snapshot}.json"
    )
    state = read_state(state_path)
    completed = set(state.get("completed", [])) if state.get("quarter_schema") == 1 else set()
    failures: dict[str, str] = state.get("failed", {})
    listing_dates = share_listing_dates(cfg)
    raw = cfg.paths.data_raw / "shares_outstanding" / "nse"
    for code, symbol in companies:
        check_cancelled()
        if code in completed:
            continue
        additions = []
        prior_error = failures.get(code, "")
        failures.pop(code, None)
        reasons: dict[date, tuple[str, str]] = {}
        try:
            query = urlencode({"index": "equities", "symbol": symbol})
            listings = json.loads(
                cache.get(
                    f"{NSE}/corporate-share-holdings-master?{query}",
                    raw / "index" / str(snapshot) / f"{code}.json",
                )
            )
            if not isinstance(listings, list):
                raise ValueError("Expected an NSE filing index list")
            for row in listings:
                check_cancelled()
                url = str(row.get("xbrl") or "")
                parsed = urlparse(url)
                supported_url = (
                    parsed.scheme == "https"
                    and parsed.hostname in ARCHIVE_HOSTS
                    and parsed.path.lower().endswith(".xml")
                )
                quarter: date | None = None
                if not row.get("date") and not supported_url:
                    log.warning(
                        "Undated NSE index row without a usable filing",
                        extra={"ctx": {"code": code, "record_id": row.get("recordId")}},
                    )
                    continue
                try:
                    if row.get("date"):
                        quarter, known, known_source = filing_dates(
                            row, cfg.fundamentals.filing_grace_days
                        )
                    else:
                        publication = _filing_publication(row)
                        if publication is None:
                            raise ValueError("Undated NSE filing has no publication time")
                        known, known_source = publication, "filing_timestamp"
                except ValueError as exc:
                    failures[code] = f"Invalid NSE filing dates: {exc}"
                    continue
                if (
                    quarter is not None
                    and not cfg.fundamentals.shares_start_date <= quarter <= snapshot
                ):
                    continue
                if not supported_url:
                    assert quarter is not None
                    reasons[quarter] = (url, "NSE index has no usable XBRL URL")
                    continue
                key = filing_cache_key(url, known)
                filing_path = raw / "filings" / code / f"{key}.json"
                tombstone = filing_path.with_suffix(".unavailable.json")
                terminal = read_state(tombstone).get("status")
                if terminal is None and url in prior_error:
                    terminal = next(
                        (status for status in (404, 410) if f": {status} " in prior_error), None
                    )
                try:
                    if terminal in (404, 410):
                        raise requests.HTTPError(response=_terminal_response(terminal))
                    payload = cache.get(url, filing_path)
                    if quarter is None:
                        quarter = _reported_xbrl_date(payload)
                        if not cfg.fundamentals.shares_start_date <= quarter <= snapshot:
                            continue
                        log.info(
                            "Recovered NSE reporting date from XBRL",
                            extra={
                                "ctx": {
                                    "code": code,
                                    "record_id": row.get("recordId"),
                                    "quarter_end": str(quarter),
                                }
                            },
                        )
                    count = parse_share_total(payload)
                except requests.RequestException as exc:
                    status = exc.response.status_code if exc.response is not None else None
                    if status in (404, 410):
                        if not tombstone.exists():
                            write_state(tombstone, {"status": status, "url": url})
                        if quarter is not None:
                            reasons[quarter] = (url, f"HTTP {status}")
                        else:
                            log.warning(
                                "NSE archive unavailable for an undated filing",
                                extra={"ctx": {"code": code, "url": url, "status": status}},
                            )
                        continue
                    failures[code] = f"{type(exc).__name__}: {exc}"
                    continue
                except (ValueError, ElementTree.ParseError) as exc:
                    log.warning(
                        "Unsupported NSE share filing",
                        extra={"ctx": {"code": code, "date": str(quarter), "reason": str(exc)}},
                    )
                    if quarter is None:
                        failures[code] = f"Unable to verify NSE reporting date: {exc}"
                    else:
                        reasons[quarter] = (url, f"Unsupported XBRL: {exc}")
                    continue
                fetched = datetime.fromisoformat(
                    json.loads(filing_path.read_text(encoding="utf-8"))["fetched_at"]
                )
                additions.append(
                    dict(
                        scrip_code=code,
                        nse_symbol=symbol,
                        quarter_end=quarter,
                        known_on=known,
                        known_on_source=known_source,
                        shares=count,
                        shares_source="filing",
                        source="nse_xbrl",
                        filing_id=str(row["recordId"]),
                        fetched_at=fetched,
                        status="fetched",
                        url=url,
                    )
                )
            if code not in failures:
                expected = expected_share_quarters(cfg, listing_dates.get(symbol), snapshot)
                fetched_quarters = {row["quarter_end"] for row in additions}
                for missing in sorted((expected | set(reasons)) - fetched_quarters):
                    unavailable_url, reason = reasons.get(
                        missing, ("", "No NSE index entry for quarter")
                    )
                    additions.append(
                        dict(
                            scrip_code=code,
                            nse_symbol=symbol,
                            quarter_end=missing,
                            known_on=pd.NaT,
                            known_on_source=None,
                            shares=None,
                            shares_source=None,
                            source="nse_xbrl",
                            filing_id=f"unavailable:{missing}",
                            fetched_at=datetime.now(IST),
                            status="unavailable",
                            url=unavailable_url,
                            unavailable_reason=reason,
                        )
                    )
        except (requests.RequestException, ValueError, KeyError) as exc:
            failures[code] = f"{type(exc).__name__}: {exc}"
        if additions:
            incoming = pd.DataFrame(additions, columns=columns)
            incoming["known_on"] = pd.to_datetime(incoming["known_on"], utc=True).astype(
                known_dtype
            )
            incoming["fetched_at"] = pd.to_datetime(incoming["fetched_at"], utc=True)
            frame = incoming if frame.empty else pd.concat([frame, incoming], ignore_index=True)
            frame = frame.drop_duplicates(["scrip_code", "quarter_end", "known_on", "filing_id"])
            _atomic_parquet(frame, destination)
        if code not in failures:
            completed.add(code)
        write_state(
            state_path, {"completed": sorted(completed), "failed": failures, "quarter_schema": 1}
        )
    return frame


def _terminal_response(status: int) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    return response


def share_listing_dates(cfg: TremorConfig) -> dict[str, date]:
    files = sorted((cfg.paths.data_raw / "master").glob("EQUITY_L_*.csv"))
    if not files:
        return {}
    frame = pd.read_csv(files[-1], dtype=str)
    frame.columns = frame.columns.str.strip()
    if not {"SYMBOL", "DATE OF LISTING"}.issubset(frame.columns):
        return {}
    frame["listing_date"] = pd.to_datetime(
        frame["DATE OF LISTING"], format="%d-%b-%Y", errors="coerce"
    ).dt.date
    return {
        str(symbol): pd.Timestamp(listed).date()
        for symbol, listed in frame[["SYMBOL", "listing_date"]]
        .dropna()
        .itertuples(index=False, name=None)
    }


def expected_share_quarters(cfg: TremorConfig, listed: date | None, snapshot: date) -> set[date]:
    if listed is None:
        return set()
    return set(
        pd.date_range(max(listed, cfg.fundamentals.shares_start_date), snapshot, freq="QE").date
    )


def collect_sectors(
    cfg: TremorConfig, companies: Iterable[tuple[str, str]], *, snapshot: date, cache: NSECache
) -> pd.DataFrame:
    """Save NSE classifications, using the official bulk file before company quotes."""
    companies = list(companies)
    destination = cfg.paths.data_interim / "sector" / "part.parquet"
    columns = [
        "scrip_code",
        "nse_symbol",
        "sector",
        "industry",
        "sector_source",
        "source",
        "snapshot_date",
    ]
    frame = pd.read_parquet(destination) if destination.exists() else pd.DataFrame(columns=columns)
    covered = set(frame.loc[frame["snapshot_date"].eq(snapshot), "scrip_code"])
    raw = cfg.paths.data_raw / "sector" / "nse" / str(snapshot)
    current_day = datetime.now(IST).date()
    outstanding = [(str(code), symbol) for code, symbol in companies if code not in covered]
    if outstanding:
        bulk = _bulk_sector_rows(cfg, outstanding, snapshot, current_day, cache)
        if not bulk.empty:
            frame = bulk if frame.empty else pd.concat([frame, bulk], ignore_index=True)
            _atomic_parquet(frame, destination)
            covered.update(bulk["scrip_code"])
    for code, symbol in companies:
        check_cancelled()
        if code in covered:
            continue
        query = urlencode(
            {"functionName": "getSymbolData", "marketType": "N", "series": "EQ", "symbol": symbol}
        )
        raw_path = raw / f"{code}.json"
        if snapshot != current_day and not raw_path.exists():
            log.warning("No cached sector for past snapshot", extra={"ctx": {"code": code}})
            continue
        try:
            payload = json.loads(
                cache.get(f"{NSE}/NextApi/apiClient/GetQuoteApi?{query}", raw_path)
            )
            info = payload["equityResponse"][0]["secInfo"] or {}
            if not isinstance(info, dict):
                raise ValueError("Unexpected NSE security metadata")
            sector = str(info.get("sector") or "").strip()
            industry = str(info.get("industryInfo") or "").strip()
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
            log.warning("Sector lookup failed", extra={"ctx": {"code": code, "reason": str(exc)}})
            continue
        row = pd.DataFrame(
            [
                [
                    code,
                    symbol,
                    sector if sector.upper() not in NO_LABEL else None,
                    industry if industry.upper() not in NO_LABEL else None,
                    "current_snapshot",
                    "nse",
                    snapshot,
                ]
            ],
            columns=columns,
        )
        frame = row if frame.empty else pd.concat([frame, row], ignore_index=True)
        _atomic_parquet(frame, destination)
    return frame


def _bulk_sector_rows(
    cfg: TremorConfig,
    companies: list[tuple[str, str]],
    snapshot: date,
    current_day: date,
    cache: NSECache,
) -> pd.DataFrame:
    raw = cfg.paths.data_raw / "sector" / "nse"
    file = raw / f"{snapshot}-ind_niftytotalmarket_list.csv"
    raw_json = raw / str(snapshot) / "total_market.json"
    if not file.exists() and snapshot != current_day and not raw_json.exists():
        return pd.DataFrame()
    try:
        mapping = _read_ticker_map(cfg)
        payload = file.read_bytes() if file.exists() else cache.get(NSE_TOTAL_MARKET, raw_json)
        indices = pd.read_csv(BytesIO(payload), dtype=str)
        identities = mapping[["scrip_code", "nse_symbol", "isin"]].assign(
            scrip_code=lambda rows: rows["scrip_code"].astype(str)
        )
        work = pd.DataFrame(companies, columns=["scrip_code", "nse_symbol"])
        matches = work.merge(identities, on=["scrip_code", "nse_symbol"], validate="one_to_one")
        result = matches.merge(
            indices[["Symbol", "ISIN Code", "Industry"]].drop_duplicates(["Symbol", "ISIN Code"]),
            left_on=["nse_symbol", "isin"],
            right_on=["Symbol", "ISIN Code"],
        )
        result = result[["scrip_code", "nse_symbol", "Industry"]].rename(
            columns={"Industry": "sector"}
        )
        result = result.loc[~result["sector"].fillna("").str.strip().str.upper().isin(NO_LABEL)]
        return result.assign(
            industry=None, sector_source="current_snapshot", source="nse", snapshot_date=snapshot
        )
    except (OSError, requests.RequestException, ValueError, KeyError) as exc:
        log.warning("NSE bulk sectors unavailable", extra={"ctx": {"reason": str(exc)}})
        return pd.DataFrame()
