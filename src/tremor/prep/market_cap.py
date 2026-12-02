"""As-of shares and prior-session price market capitalization.

Phase: 1 | Requirements: F4, N1, N4
In: dated shares, verified listing date, exchange calendar, prices and split factors.
Out: INR market capitalization and the filing lineage used.
Rule: require a strictly prior public timestamp and a matching share/price basis.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from math import isfinite

import pandas as pd

from tremor.core.logging import get_logger
from tremor.ingest.fundamentals import IST

log = get_logger(__name__)


@dataclass(frozen=True)
class ShareBasisChange:
    effective_date: date
    known_on: datetime
    factor: float


@dataclass(frozen=True)
class MarketCap:
    value: float
    prior_session: date
    basis_shares: float
    known_on: datetime
    quarter_end: date
    shares_source: str


def market_cap_pit(
    scrip_code: str,
    on: date,
    *,
    shares: pd.DataFrame,
    prices: pd.DataFrame,
    trading_days: Iterable[date],
    listing_date: date,
    splits: Iterable[ShareBasisChange] = (),
    unresolved_capital_dates: Iterable[date] = (),
) -> MarketCap | None:
    """Return market cap from caller-supplied verified prices and corporate actions.

    Price rows carry `close_basis` of raw or split_adjusted. For the latter,
    `share_basis_factor` converts shares on the prior session's as-traded basis to
    the exact split basis of the supplied close. Dividend adjustments are excluded.
    """
    if on < listing_date or shares.empty or prices.empty:
        return None
    prior = max((day for day in trading_days if day < on), default=None)
    if prior is None or prior < listing_date:
        return None
    cutoff = pd.Timestamp(datetime.combine(on, datetime.min.time(), tzinfo=IST))
    known = pd.to_datetime(shares["known_on"], utc=True)
    quarters = pd.to_datetime(shares["quarter_end"]).dt.date
    dated = shares.assign(_known=known, _quarter=quarters)
    candidates = dated.loc[
        shares["scrip_code"].astype(str).eq(scrip_code)
        & known.lt(cutoff)
        & quarters.le(prior)
        & shares["shares_source"].isin(["filing", "filing_carried_forward"])
    ]
    if candidates.empty:
        return None
    selected = candidates.sort_values(["_quarter", "_known"]).iloc[-1]
    quarter = selected["_quarter"]
    equivalent = candidates.loc[
        candidates["_quarter"].eq(quarter) & candidates["_known"].eq(selected["_known"])
    ]
    if equivalent["shares"].nunique() != 1:
        return None
    if any(quarter < day <= prior for day in unresolved_capital_dates):
        return None
    count = float(selected["shares"])
    if not isfinite(count) or count <= 0:
        return None
    change_applied = False
    for split in splits:
        if quarter < split.effective_date <= prior:
            if split.known_on.tzinfo is None or split.known_on >= cutoff:
                return None
            if not isfinite(split.factor) or split.factor <= 0:
                return None
            count *= split.factor
            change_applied = True
    bar = prices.loc[
        prices["scrip_code"].astype(str).eq(scrip_code)
        & pd.to_datetime(prices["date"]).dt.date.eq(prior)
    ]
    if len(bar) != 1:
        return None
    row = bar.iloc[0]
    if row["close_basis"] == "split_adjusted":
        factor = float(row["share_basis_factor"])
        if not isfinite(factor) or factor <= 0:
            return None
        count *= factor
    elif row["close_basis"] != "raw":
        return None
    value = count * float(row["close"])
    if not isfinite(value) or value <= 0:
        return None
    return MarketCap(
        value,
        prior,
        count,
        selected["_known"].tz_convert(IST).to_pydatetime(),
        quarter,
        "filing_carried_forward" if change_applied else str(selected["shares_source"]),
    )
