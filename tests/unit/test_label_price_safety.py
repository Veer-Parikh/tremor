"""Network-free tests for excluding events with suspect or missing price bars."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from tremor.ingest.price_checks import EVENT_FLAG_COLUMNS
from tremor.prep.labels import split_usable_events


def _series(days: list[date], tickers: list[str]) -> pd.DataFrame:
    return pd.DataFrame(
        [{"ticker": ticker, "date": day, "close": 100.0} for ticker in tickers for day in days]
    )


def test_suspect_unadjusted_bar_excludes_event_window() -> None:
    days = [date(2026, 1, 1) + timedelta(days=index) for index in range(8)]
    events = pd.DataFrame(
        [
            {"scrip_code": "100001", "t0": days[2]},
            {"scrip_code": "100002", "t0": days[2]},
        ]
    )
    prices = _series(days, ["100001", "100002"])
    bench = pd.DataFrame({"date": days, "close": [100.0] * len(days)})
    event_flags = pd.DataFrame(
        [
            {
                "ticker": "100001",
                "date": days[4],
                "close_to_close_return": -0.5,
                "flag_type": "suspect_unadjusted",
                "has_action_nearby": False,
                "resolved": False,
            }
        ],
        columns=EVENT_FLAG_COLUMNS,
    )

    usable, unusable = split_usable_events(
        events,
        prices,
        bench,
        pd.DataFrame({"date": days}),
        event_flags,
        [1, 2],
    )

    assert usable["scrip_code"].tolist() == ["100002"]
    assert unusable["scrip_code"].tolist() == ["100001"]
    assert not unusable.iloc[0]["price_usable"]
    assert unusable.iloc[0]["price_unusable_reason"] == "unresolved_suspect_unadjusted_price"


def test_action_related_demerger_bar_excludes_label_window() -> None:
    days = [date(2026, 1, 1) + timedelta(days=index) for index in range(8)]
    events = pd.DataFrame([{"scrip_code": "100001", "t0": days[2]}])
    prices = _series(days, ["100001"])
    prices.loc[prices["date"] >= days[4], "close"] = 50.0
    bench = pd.DataFrame({"date": days, "close": [100.0] * len(days)})
    event_flags = pd.DataFrame(
        [
            {
                "ticker": "100001",
                "date": days[4],
                "close_to_close_return": -0.5,
                "flag_type": "action_related",
                "has_action_nearby": True,
                "resolved": True,
            }
        ],
        columns=EVENT_FLAG_COLUMNS,
    )

    usable, unusable = split_usable_events(
        events,
        prices,
        bench,
        pd.DataFrame({"date": days}),
        event_flags,
        [1, 2],
    )

    assert usable.empty
    assert unusable["scrip_code"].tolist() == ["100001"]
    assert unusable.iloc[0]["price_unusable_reason"] == "action_related_price_event"


def test_missing_required_stock_bar_marks_event_unusable() -> None:
    days = [date(2026, 1, 1) + timedelta(days=index) for index in range(8)]
    events = pd.DataFrame([{"scrip_code": "100001", "t0": days[2]}])
    prices = _series(days, ["100001"])
    prices = prices.loc[prices["date"] != days[4]]
    bench = pd.DataFrame({"date": days, "close": [100.0] * len(days)})
    event_flags = pd.DataFrame(columns=EVENT_FLAG_COLUMNS)

    usable, unusable = split_usable_events(
        events,
        prices,
        bench,
        pd.DataFrame({"date": days}),
        event_flags,
        [1, 2],
    )

    assert usable.empty
    assert unusable.iloc[0]["price_unusable_reason"] == "required_stock_bar_missing"
