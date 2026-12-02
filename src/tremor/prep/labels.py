"""Abnormal returns and binary labels.

Phase: 2 | Requirements: F6
Contract (docs/architecture/data-contracts.md):
    In:   events, prices_adj, benchmark
    Out:  ar_1d, ar_5d, label_1d, label_5d (+ class-balance report)
    Rule: Return base is the close BEFORE t0. Only labels may look forward in time.
"""

from __future__ import annotations

from datetime import date
from typing import Any, cast

import pandas as pd

from tremor.core.logging import get_logger
from tremor.ingest.price_checks import EVENT_FLAG_COLUMNS

log = get_logger(__name__)


def abnormal_return(
    stock_close: pd.Series, bench_close: pd.Series, t0: pd.Timestamp, horizon: int
) -> float:
    """(stock[t0+h-1] / stock[t0-1] - 1) - (bench[t0+h-1] / bench[t0-1] - 1)."""
    raise NotImplementedError("Phase 2")


def _event_day(value: object) -> date:
    """Convert date-like table values to plain trading dates."""
    return cast(date, pd.Timestamp(value).date())


def _session_days(frame: pd.DataFrame) -> list[date]:
    return sorted({_event_day(value) for value in frame["date"].dropna()})


def split_usable_events(
    events: pd.DataFrame,
    prices: pd.DataFrame,
    bench: pd.DataFrame,
    trading_days: pd.DataFrame,
    price_event_flags: pd.DataFrame,
    horizons: list[int],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Separate events with complete, non-suspect price windows from unusable events."""
    if not horizons or any(horizon < 1 for horizon in horizons):
        raise ValueError("horizons must contain positive trading-day counts")
    if "t0" not in events.columns or not ({"scrip_code", "ticker"} & set(events.columns)):
        raise ValueError("events must contain t0 and either scrip_code or ticker")
    if not {"ticker", "date"}.issubset(prices.columns):
        raise ValueError("prices must contain ticker and date")
    if "date" not in bench.columns or "date" not in trading_days.columns:
        raise ValueError("benchmark and trading calendar must contain date")
    if not set(EVENT_FLAG_COLUMNS).issubset(price_event_flags.columns):
        raise ValueError(f"price_event_flags must contain {EVENT_FLAG_COLUMNS}")

    sessions = _session_days(trading_days)
    session_index = {day: index for index, day in enumerate(sessions)}
    normalized_prices = prices.assign(date=prices["date"].map(_event_day))
    price_dates = {
        str(ticker): set(group["date"]) for ticker, group in normalized_prices.groupby("ticker")
    }
    benchmark_dates = set(bench["date"].dropna().map(_event_day))
    relevant_flag = price_event_flags["flag_type"].eq("action_related") | (
        price_event_flags["flag_type"].eq("suspect_unadjusted")
        & ~price_event_flags["resolved"].astype(bool)
    )
    flagged_price_events = price_event_flags.loc[relevant_flag]
    flagged_dates = {
        str(ticker): set(group["date"].map(_event_day))
        for ticker, group in flagged_price_events.groupby("ticker")
    }
    flagged_types = {
        str(ticker): {
            day: set(group.loc[group["date"].map(_event_day).eq(day), "flag_type"].astype(str))
            for day in group["date"].map(_event_day).unique()
        }
        for ticker, group in flagged_price_events.groupby("ticker")
    }

    usable_indices: list[Any] = []
    unusable: list[tuple[Any, str]] = []
    max_horizon = max(horizons)
    for index, row in events.iterrows():
        identity = row.get("scrip_code")
        if identity is None or pd.isna(identity):
            identity = row.get("ticker")
        ticker = str(identity)
        t0 = _event_day(row["t0"])
        if t0 not in session_index:
            unusable.append((index, "t0_not_in_trading_calendar"))
            continue
        position = session_index[t0]
        first_position = position - 1
        last_position = position + max_horizon
        if first_position < 0 or last_position >= len(sessions):
            unusable.append((index, "required_window_outside_available_calendar"))
            continue
        required_days = set(sessions[first_position : last_position + 1])
        if not required_days.issubset(price_dates.get(ticker, set())):
            unusable.append((index, "required_stock_bar_missing"))
            continue
        if not required_days.issubset(benchmark_dates):
            unusable.append((index, "required_benchmark_bar_missing"))
            continue
        touched_flags = required_days.intersection(flagged_dates.get(ticker, set()))
        if touched_flags:
            touched_types = {
                flag_type
                for flagged_day in touched_flags
                for flag_type in flagged_types.get(ticker, {}).get(flagged_day, set())
            }
            reason = (
                "action_related_price_event"
                if "action_related" in touched_types
                else "unresolved_suspect_unadjusted_price"
            )
            unusable.append((index, reason))
            continue
        usable_indices.append(index)

    unusable_indices = [index for index, _ in unusable]
    usable = events.loc[usable_indices].copy()
    usable["price_usable"] = True
    usable["price_unusable_reason"] = None
    excluded = events.loc[unusable_indices].copy()
    excluded["price_usable"] = False
    excluded["price_unusable_reason"] = [reason for _, reason in unusable]
    return usable, excluded


def build_labels(
    events: pd.DataFrame,
    prices: pd.DataFrame,
    bench: pd.DataFrame,
    horizons: list[int],
    threshold: float,
) -> pd.DataFrame:
    raise NotImplementedError("Phase 2")
