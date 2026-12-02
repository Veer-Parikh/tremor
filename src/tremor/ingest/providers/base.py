"""Price provider contracts (Phase 1, F3).

In: An instrument identifier and inclusive date range.
Out: Standard daily price columns with no provider-specific metadata.
Rule: Providers must not invent fields that their source does not supply.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol, runtime_checkable

import pandas as pd

DAILY_PRICE_COLUMNS = ["date", "open", "high", "low", "close", "adj_close", "volume"]


@runtime_checkable
class PriceProvider(Protocol):
    """Source contract for daily price series."""

    def get_daily_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        """Return rows using :data:`DAILY_PRICE_COLUMNS` for an inclusive date range."""


@runtime_checkable
class BatchPriceProvider(Protocol):
    """Optional batching and corporate-action extension for price providers."""

    def get_daily_prices_batch(
        self, tickers: list[str], start: date, end: date
    ) -> dict[str, pd.DataFrame]:
        """Return a standard daily price frame for each requested provider ticker."""

    def pop_actions(self, ticker: str) -> pd.DataFrame:
        """Return and clear provider actions collected with the latest price request."""
