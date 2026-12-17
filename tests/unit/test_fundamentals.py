"""Offline Step 7B acceptance for publication timing and price basis."""

import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest
import requests

from tremor.common.io import write_raw_json, write_state
from tremor.core.config import TremorConfig
from tremor.ingest.fundamentals import (
    IST,
    NSECache,
    collect_shares,
    filing_cache_key,
    filing_dates,
    parse_share_total,
    sector_at,
)
from tremor.pipeline.backfill_plan import render_backfill_plan
from tremor.prep.market_cap import ShareBasisChange, market_cap_pit

DAY = date(2026, 11, 30)
PRIOR = date(2026, 11, 27)
LISTING = date(2024, 8, 26)


def _shares(known_on: date = date(2026, 10, 12)) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "scrip_code": ["544232"],
            "quarter_end": [date(2026, 9, 30)],
            "known_on": [datetime.combine(known_on, datetime.min.time(), tzinfo=IST)],
            "shares": [100],
            "shares_source": ["filing"],
        }
    )


def _prices(close: float, basis: str = "raw", factor: float = 1) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "scrip_code": ["544232"],
            "date": [PRIOR],
            "close": [close],
            "close_basis": [basis],
            "share_basis_factor": [factor],
        }
    )


def test_market_cap_matches_raw_and_split_adjusted_basis() -> None:
    raw = market_cap_pit(
        "544232",
        DAY,
        shares=_shares(),
        prices=_prices(250),
        trading_days=[PRIOR],
        listing_date=LISTING,
    )
    adjusted = market_cap_pit(
        "544232",
        DAY,
        shares=_shares(),
        prices=_prices(50, "split_adjusted", 5),
        trading_days=[PRIOR],
        listing_date=LISTING,
    )
    assert raw is not None and adjusted is not None
    assert raw.value == adjusted.value == 25_000
    assert raw.basis_shares == 100 and adjusted.basis_shares == 500
    effective = ShareBasisChange(PRIOR, datetime(2026, 11, 15, tzinfo=IST), 5)
    post_split = market_cap_pit(
        "544232",
        DAY,
        shares=_shares(),
        prices=_prices(50),
        trading_days=[PRIOR],
        listing_date=LISTING,
        splits=[effective],
    )
    assert post_split is not None and post_split.value == raw.value


def test_no_filing_and_same_day_filing_are_excluded() -> None:
    for shares in (_shares().iloc[:0], _shares(DAY), _shares(date(2026, 12, 1))):
        assert (
            market_cap_pit(
                "544232",
                DAY,
                shares=shares,
                prices=_prices(250),
                trading_days=[PRIOR],
                listing_date=LISTING,
            )
            is None
        )
    filings = pd.concat([_shares().assign(shares=100), _shares(DAY).assign(shares=200)])
    earlier = market_cap_pit(
        "544232",
        DAY,
        shares=filings,
        prices=_prices(250),
        trading_days=[PRIOR],
        listing_date=LISTING,
    )
    assert earlier is not None and earlier.basis_shares == 100


def test_market_cap_is_missing_before_listing() -> None:
    assert (
        market_cap_pit(
            "544232",
            date(2022, 1, 3),
            shares=_shares(),
            prices=_prices(250),
            trading_days=[date(2021, 12, 31)],
            listing_date=LISTING,
        )
        is None
    )


def test_filing_publication_and_quarter_fallback() -> None:
    quarter, known, source = filing_dates(
        {
            "date": "30-SEP-2026",
            "submissionDate": "12-OCT-2026",
            "broadcastDate": "12-OCT-2026 17:35:11",
            "revisionDate": "20-OCT-2026",
        },
        21,
    )
    assert quarter == date(2026, 9, 30)
    assert known == datetime(2026, 10, 20, tzinfo=IST)
    assert source == "filing_timestamp"
    assert filing_dates({"date": "30-SEP-2026"}, 21)[1:] == (
        datetime(2026, 10, 21, tzinfo=IST),
        "quarter_end_plus_21d",
    )


def test_issuer_total_ignores_lower_taxonomy_context() -> None:
    payload = b"""<xbrl>
      <NumberOfShares contextRef="PublicShareholdingI">7</NumberOfShares>
      <NumberOfShares contextRef="ShareholdingPatternI">100</NumberOfShares>
      <NumberOfFullyPaidUpEquityShares contextRef="ShareholdingPatternI">90</NumberOfFullyPaidUpEquityShares>
      <NumberOfSharesUnderlyingOutstandingDepositoryReceipts contextRef="ShareholdingPatternI">10</NumberOfSharesUnderlyingOutstandingDepositoryReceipts>
    </xbrl>"""
    assert parse_share_total(payload) == 100


def test_shares_collector_resumes_from_completed_symbol(cfg: TremorConfig) -> None:
    listing = [
        {
            "date": "30-SEP-2026",
            "broadcastDate": "12-OCT-2026 17:35:11",
            "recordId": "101",
            "xbrl": "https://nsearchives.nseindia.in/corporate/xbrl/example.xml",
        }
    ]
    xml = """<xbrl>
      <NumberOfShares contextRef="ShareholdingPatternI">100</NumberOfShares>
      <NumberOfFullyPaidUpEquityShares contextRef="ShareholdingPatternI">100</NumberOfFullyPaidUpEquityShares>
    </xbrl>"""
    calls: list[str] = []

    class FixtureCache(NSECache):
        def get(self, url: str, destination: Path) -> bytes:
            calls.append(url)
            body = xml if url.endswith(".xml") else json.dumps(listing)
            write_raw_json(
                destination,
                {"body": body},
                {"url": url},
                fetched_at=datetime(2026, 12, 2, tzinfo=IST),
            )
            return body.encode("utf-8")

    cache = FixtureCache(cfg)
    try:
        symbols = [("544232", "INTERARCH")]
        first = collect_shares(cfg, symbols, snapshot=date(2026, 12, 2), cache=cache)
        second = collect_shares(cfg, symbols, snapshot=date(2026, 12, 2), cache=cache)
    finally:
        cache.session.close()
    assert len(calls) == 2
    assert first["known_on_source"].tolist() == ["filing_timestamp"]
    pd.testing.assert_frame_equal(first, second)


def test_backfill_plan_mentions_assumptions_and_does_not_create_paths(cfg: TremorConfig) -> None:
    before = list(cfg.paths.data_raw.parent.rglob("*"))
    plan = render_backfill_plan(cfg)
    assert "offline" in plan and "at most 100" in plan and "23 quarterly XBRLs" in plan
    assert before == list(cfg.paths.data_raw.parent.rglob("*"))


def test_sector_uses_current_snapshot_when_only_later_label_exists() -> None:
    sectors = pd.DataFrame(
        {
            "scrip_code": ["544232"],
            "sector": ["Construction"],
            "industry": ["Construction"],
            "snapshot_date": [date(2026, 12, 2)],
        }
    )
    label = sector_at("544232", date(2025, 1, 5), sectors)
    assert label is not None and label.sector == "Construction"
    assert label.sector_source == "current_snapshot"
    assert label.snapshot_date == date(2026, 12, 2)


def test_missing_xbrl_is_terminal_and_saved_once(cfg: TremorConfig) -> None:
    url = "https://nsearchives.nseindia.in/corporate/xbrl/missing.xml"
    calls: list[str] = []

    class MissingFiling(NSECache):
        def get(self, url: str, destination: Path) -> bytes:
            calls.append(url)
            if url.endswith(".xml"):
                response = requests.Response()
                response.status_code = 404
                raise requests.HTTPError(response=response)
            return json.dumps(
                [{"date": "31-DEC-2021", "recordId": "1", "xbrl": filing_url}]
            ).encode()

    filing_url = url
    cache = MissingFiling(cfg)
    try:
        companies = [("532980", "GOKUL")]
        first = collect_shares(cfg, companies, snapshot=date(2026, 12, 2), cache=cache)
        again = collect_shares(cfg, companies, snapshot=date(2026, 12, 2), cache=cache)
    finally:
        cache.session.close()
    assert calls.count(url) == 1
    assert first[["status", "url", "unavailable_reason"]].values.tolist() == [
        ["unavailable", url, "HTTP 404"]
    ]
    pd.testing.assert_frame_equal(first, again)


def test_shares_resume_requests_only_uncached_filing(
    cfg: TremorConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    done_code, pending_code = "111111", "222222"
    base = "https://nsearchives.nseindia.in/corporate/xbrl/"
    raw = cfg.paths.data_raw / "shares_outstanding" / "nse"
    state = cfg.paths.artifacts / "state" / "shares_outstanding"
    write_state(
        state / f"{cfg.fundamentals.shares_start_date}_{DAY}.json",
        {"quarter_schema": 1, "completed": [done_code], "failed": {}},
    )
    rows = [
        {"date": "30-JUN-2026", "recordId": "one", "xbrl": base + "cached.xml"},
        {"date": "30-SEP-2026", "recordId": "two", "xbrl": base + "pending.xml"},
    ]
    xml = (
        '<xbrl><NumberOfShares contextRef="ShareholdingPatternI">100</NumberOfShares>'
        '<NumberOfFullyPaidUpEquityShares contextRef="ShareholdingPatternI">100'
        "</NumberOfFullyPaidUpEquityShares></xbrl>"
    )
    _, known, _ = filing_dates(rows[0], cfg.fundamentals.filing_grace_days)
    key = filing_cache_key(rows[0]["xbrl"], known)
    write_raw_json(raw / "filings" / pending_code / f"{key}.json", {"body": xml}, {}, known)
    write_raw_json(
        raw / "index" / str(DAY) / f"{pending_code}.json",
        {"body": json.dumps(rows)},
        {},
        known,
    )
    calls: list[str] = []

    def get(_cache: NSECache, url: str) -> requests.Response:
        calls.append(url)
        response = requests.Response()
        response.status_code = 200
        response._content = xml.encode()
        return response

    monkeypatch.setattr(NSECache, "_request", get)
    cache = NSECache(cfg)
    try:
        saved = collect_shares(
            cfg, [(done_code, "DONE"), (pending_code, "OPEN")], snapshot=DAY, cache=cache
        )
    finally:
        cache.session.close()
    assert calls == [base + "pending.xml"]
    assert saved["shares"].tolist() == [100, 100]


def test_missing_index_date_uses_xbrl_report_date_and_publication(cfg: TremorConfig) -> None:
    listing = [
        {
            "date": None,
            "broadcastDate": "08-APR-2024 06:14:03",
            "recordId": "185937",
            "xbrl": "https://nsearchives.nseindia.in/corporate/xbrl/example.xml",
        }
    ]
    xml = """<xbrl>
      <DateOfReport contextRef="ShareholdingPatternI">2024-03-31</DateOfReport>
      <NumberOfShares contextRef="ShareholdingPatternI">100</NumberOfShares>
      <NumberOfFullyPaidUpEquityShares contextRef="ShareholdingPatternI">100</NumberOfFullyPaidUpEquityShares>
    </xbrl>"""
    calls = []

    class FixtureCache(NSECache):
        def get(self, url: str, destination: Path) -> bytes:
            calls.append(url)
            body = xml if url.endswith(".xml") else json.dumps(listing)
            write_raw_json(
                destination,
                {"body": body},
                {"url": url},
                fetched_at=datetime(2026, 12, 2, tzinfo=IST),
            )
            return body.encode("utf-8")

    cache = FixtureCache(cfg)
    try:
        args = {"snapshot": date(2026, 12, 2), "cache": cache}
        rows = collect_shares(cfg, [("524412", "TEST")], **args)
        rerun = collect_shares(cfg, [("524412", "TEST")], **args)
    finally:
        cache.session.close()

    assert rows["quarter_end"].tolist() == [date(2024, 3, 31)]
    assert rows["known_on"].tolist() == [datetime(2024, 4, 8, 6, 14, 3, tzinfo=IST)]
    assert rows["shares"].tolist() == [100]
    assert len(calls) == 2
    pd.testing.assert_frame_equal(rows, rerun)
