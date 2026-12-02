"""Network-free tests for non-destructive daily price quality flags."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from tremor.ingest.price_checks import (
    EVENT_FLAG_COLUMNS,
    QUALITY_COLUMNS,
    build_price_event_flags,
    check_price_quality,
    filter_off_calendar_zero_volume_prices,
    record_price_bar_gap,
    run_price_checks,
)


def _row(day: date, close: float, *, high: float, low: float, volume: float) -> dict[str, object]:
    return {
        "date": day,
        "ticker": "500002",
        "open": close,
        "high": high,
        "low": low,
        "close": close,
        "adj_close": close,
        "volume": volume,
    }


def test_quality_checks_flag_each_requested_issue_and_keep_rows(cfg) -> None:  # type: ignore[no-untyped-def]
    prices = pd.DataFrame(
        [
            _row(date(2026, 1, 1), 100.0, high=102.0, low=98.0, volume=10.0),
            _row(date(2026, 1, 1), 101.0, high=102.0, low=98.0, volume=10.0),
            _row(date(2026, 1, 2), 140.0, high=130.0, low=135.0, volume=0.0),
            _row(date(2026, 1, 3), 0.0, high=1.0, low=2.0, volume=0.0),
        ]
    )
    calendar = pd.DataFrame({"date": [date(2026, 1, day) for day in (1, 2, 3, 4)]})
    actions = pd.DataFrame(
        {
            "ticker": [None],
            "scrip_code": ["500002"],
            "ex_date": [date(2026, 1, 2)],
            "action_type": ["bonus"],
        }
    )

    flags = check_price_quality(cfg, prices, calendar, actions)

    assert list(flags.columns) == QUALITY_COLUMNS
    assert len(prices) == 4
    assert {
        "duplicate_date",
        "non_positive_price",
        "high_below_low",
        "zero_volume",
        "missing_trading_day",
        "extreme_close_return",
    }.issubset(set(flags["flag"]))
    spike = flags.loc[flags["flag"] == "extreme_close_return"].iloc[0]
    assert spike["date"] == date(2026, 1, 2)
    assert spike["corporate_action_related"]
    assert spike["corporate_action_types"] == "bonus"


def test_run_quality_checks_persists_report(cfg) -> None:  # type: ignore[no-untyped-def]
    prices = pd.DataFrame([_row(date(2026, 1, 1), 100.0, high=102.0, low=98.0, volume=1.0)])
    calendar = pd.DataFrame({"date": [date(2026, 1, 1)]})
    report = run_price_checks(cfg, prices, calendar, pd.DataFrame())
    destination = Path(cfg.paths.data_interim) / "dq" / "price_flags.parquet"
    assert report.empty
    assert destination.exists()
    assert list(pd.read_parquet(destination).columns) == QUALITY_COLUMNS
    assert (Path(cfg.paths.data_interim) / "dq" / "price_event_flags.parquet").exists()
    assert (Path(cfg.paths.data_interim) / "dq" / "dropped_price_rows.parquet").exists()


def test_run_quality_checks_bounds_missing_days_to_requested_and_stored_range(
    cfg,
) -> None:  # type: ignore[no-untyped-def]
    prices = pd.DataFrame(
        [
            _row(date(2026, 1, 2), 100.0, high=102.0, low=98.0, volume=10.0),
            _row(date(2026, 1, 4), 101.0, high=103.0, low=99.0, volume=10.0),
        ]
    )
    calendar = pd.DataFrame({"date": [date(2026, 1, day) for day in range(1, 6)]})

    report = run_price_checks(
        cfg,
        prices,
        calendar,
        pd.DataFrame(),
        calendar_start=date(2026, 1, 2),
        calendar_end=date(2026, 1, 4),
    )

    missing = report.loc[report["flag"] == "missing_trading_day", "date"].tolist()
    assert missing == [date(2026, 1, 3)]


def test_price_event_flags_mark_unexplained_large_returns(cfg) -> None:  # type: ignore[no-untyped-def]
    prices = pd.DataFrame(
        [
            {**_row(date(2026, 1, 1), 100.0, high=102, low=98, volume=10)},
            {**_row(date(2026, 1, 2), 60.0, high=62, low=58, volume=10)},
        ]
    )
    actions = pd.DataFrame(columns=["scrip_code", "ex_date", "action_type"])

    flags = build_price_event_flags(cfg, prices, actions)

    assert list(flags.columns) == EVENT_FLAG_COLUMNS
    assert len(flags) == 1
    assert flags.iloc[0]["flag_type"] == "suspect_unadjusted"
    assert not flags.iloc[0]["has_action_nearby"]
    assert not flags.iloc[0]["resolved"]


def test_price_event_flags_recognize_nearby_action_announcement(cfg) -> None:  # type: ignore[no-untyped-def]
    prices = pd.DataFrame(
        [
            _row(date(2026, 1, 1), 100.0, high=102, low=98, volume=10),
            _row(date(2026, 1, 15), 60.0, high=62, low=58, volume=10),
        ]
    )
    announcements = pd.DataFrame(
        {
            "scrip_code": ["500002"],
            "category": ["Corp. Action"],
            "dissemination_time_ist": [pd.Timestamp("2026-01-02T18:00:00+05:30")],
        }
    )

    flags = build_price_event_flags(cfg, prices, announcements=announcements)

    assert flags.iloc[0]["flag_type"] == "action_related"
    assert flags.iloc[0]["has_action_nearby"]


def test_only_zero_volume_stock_rows_outside_calendar_are_dropped_and_audited() -> None:
    prices = pd.DataFrame(
        [
            _row(date(2026, 1, 1), 100.0, high=102, low=98, volume=0),
            _row(date(2026, 1, 2), 101.0, high=103, low=99, volume=0),
            {
                **_row(date(2026, 1, 1), 100.0, high=102, low=98, volume=0),
                "ticker": "^NSEI",
            },
        ]
    )

    retained, dropped = filter_off_calendar_zero_volume_prices(
        prices,
        pd.DataFrame({"date": [date(2026, 1, 2)]}),
    )

    assert set(retained["ticker"]) == {"500002", "^NSEI"}
    assert len(retained) == 2
    assert dropped[["ticker", "date", "reason"]].to_dict("records") == [
        {
            "ticker": "500002",
            "date": date(2026, 1, 1),
            "reason": "zero volume on date outside official trading calendar",
        }
    ]


def test_missing_price_bar_is_recorded_without_forward_filling(cfg) -> None:  # type: ignore[no-untyped-def]
    path = record_price_bar_gap(
        cfg,
        ticker="532149",
        day=date(2026, 11, 30),
        provider="yfinance",
        bhavcopy_available=True,
        bhavcopy_close=163.6,
        raw_file="data/raw/bhavcopy_bse/date=2026-11-30/bhavcopy.CSV",
    )

    record = pd.read_parquet(path).iloc[0]
    assert record["provider_missing"]
    assert record["bhavcopy_available"]
    assert record["bhavcopy_close"] == 163.6
    assert "no bar" in record["reason"]


def test_later_quality_refresh_preserves_observed_duplicate_flags(
    cfg,
) -> None:  # type: ignore[no-untyped-def]
    duplicate = _row(date(2026, 1, 1), 100.0, high=102.0, low=98.0, volume=1.0)
    prices = pd.DataFrame([duplicate, duplicate])
    calendar = pd.DataFrame({"date": [date(2026, 1, 1)]})
    run_price_checks(
        cfg,
        prices,
        calendar,
        pd.DataFrame(),
        observed_prices=prices,
    )

    refreshed = run_price_checks(cfg, prices.iloc[[0]], calendar, pd.DataFrame())

    assert set(refreshed["flag"]) == {"duplicate_date"}


def test_zero_volume_check_skips_index_series(cfg) -> None:  # type: ignore[no-untyped-def]
    prices = pd.DataFrame(
        [
            {
                **_row(
                    date(2026, 1, 1),
                    100.0,
                    high=102.0,
                    low=98.0,
                    volume=0.0,
                ),
                "ticker": "^NSEI",
            },
            {
                **_row(
                    date(2026, 1, 1),
                    100.0,
                    high=102.0,
                    low=98.0,
                    volume=0.0,
                ),
                "ticker": "BSE:SENSEX",
            },
        ]
    )
    calendar = pd.DataFrame({"date": [date(2026, 1, 1)]})

    flags = check_price_quality(cfg, prices, calendar, pd.DataFrame())

    assert "zero_volume" not in set(flags["flag"])
