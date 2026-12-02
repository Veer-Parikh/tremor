"""Price-source provider implementations for Phase 1."""

from tremor.core.config import TremorConfig
from tremor.ingest.providers.base import PriceProvider
from tremor.ingest.providers.bse_bhavcopy_provider import BSEBhavcopyProvider
from tremor.ingest.providers.indianapi_provider import IndianAPIProvider
from tremor.ingest.providers.yfinance_provider import YahooDownloader, YFinanceProvider


def create_price_provider(
    cfg: TremorConfig,
    source: str | None = None,
    *,
    downloader: YahooDownloader | None = None,
) -> PriceProvider:
    """Create the configured source provider without silently substituting another source."""
    selected = source or cfg.data.price_source
    if selected == "yfinance":
        return YFinanceProvider(cfg, downloader=downloader)
    if selected == "indianapi":
        if downloader is not None:
            raise ValueError("The yfinance downloader hook cannot be used with IndianAPI")
        return IndianAPIProvider(cfg)
    raise ValueError(f"No daily PriceProvider is implemented for {selected!r}")


__all__ = [
    "BSEBhavcopyProvider",
    "IndianAPIProvider",
    "PriceProvider",
    "YFinanceProvider",
    "create_price_provider",
]
