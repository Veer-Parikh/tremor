"""Daily BSE equity bhavcopy source for validation (Phase 1, F3).

In: BSE scrip code and inclusive date range.
Out: standardized daily bars parsed from immutable BSE bhavcopy CSV files.
Rule: Use only observed CSV fields; do not forward-fill missing bars.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from tremor.common.io import write_raw_json
from tremor.core.config import TremorConfig
from tremor.ingest.bse_client import BSEClient, BSEFactory
from tremor.ingest.providers.base import DAILY_PRICE_COLUMNS, PriceProvider

_IST = ZoneInfo("Asia/Kolkata")
_BHAVCOPY_FIELDS = (
    "TradDt",
    "FinInstrmId",
    "OpnPric",
    "HghPric",
    "LwPric",
    "ClsPric",
    "TtlTradgVol",
)


def parse_bhavcopy_prices(
    payload: pd.DataFrame, scrip_code: str, trading_day: date
) -> pd.DataFrame:
    """Parse one scrip's bar using field names observed in BSE's downloaded CSV."""
    missing = [field for field in _BHAVCOPY_FIELDS if field not in payload.columns]
    if missing:
        raise ValueError(f"BSE bhavcopy is missing observed fields: {missing}")
    instrument_ids = payload["FinInstrmId"].astype(str).str.strip()
    dates = pd.to_datetime(payload["TradDt"], errors="raise").dt.date
    matches = payload.loc[instrument_ids.eq(str(scrip_code)) & dates.eq(trading_day)]
    if len(matches) > 1:
        raise ValueError(f"BSE bhavcopy has multiple equity rows for scrip {scrip_code}")
    if matches.empty:
        return pd.DataFrame(columns=DAILY_PRICE_COLUMNS)

    row = matches.iloc[0]
    close = float(row["ClsPric"])
    return pd.DataFrame(
        [
            {
                "date": trading_day,
                "open": float(row["OpnPric"]),
                "high": float(row["HghPric"]),
                "low": float(row["LwPric"]),
                "close": close,
                "adj_close": float("nan"),
                "volume": float(row["TtlTradgVol"]),
            }
        ],
        columns=DAILY_PRICE_COLUMNS,
    )


class BSEBhavcopyProvider(PriceProvider):
    """Download/cache official BSE bhavcopy files and expose standard bars."""

    def __init__(
        self,
        cfg: TremorConfig,
        *,
        client_factory: BSEFactory | None = None,
    ) -> None:
        self.cfg = cfg
        self.client_factory = client_factory
        self._day_cache: dict[date, pd.DataFrame] = {}

    def _existing_file(self, trading_day: date) -> Path | None:
        folder = Path(self.cfg.paths.data_raw) / "bhavcopy_bse" / f"date={trading_day.isoformat()}"
        files = sorted(folder.rglob("*.CSV"), key=lambda path: path.stat().st_mtime, reverse=True)
        return files[0] if files else None

    def _download_file(self, trading_day: date) -> Path:
        existing = self._existing_file(trading_day)
        if existing is not None:
            return existing

        fetched_at = datetime.now(_IST)
        stamp = fetched_at.strftime("%Y%m%dT%H%M%S%f%z")
        folder = (
            Path(self.cfg.paths.data_raw)
            / "bhavcopy_bse"
            / f"date={trading_day.isoformat()}"
            / f"run={stamp}"
        )
        folder.mkdir(parents=True, exist_ok=True)
        client = BSEClient(self.cfg, client_factory=self.client_factory)
        with client:
            csv_path = client.bhavcopy_report(trading_day, folder)
        payload = csv_path.read_bytes()
        write_raw_json(
            csv_path.with_suffix(csv_path.suffix + ".json"),
            {
                "response_file": csv_path.name,
                "sha256": hashlib.sha256(payload).hexdigest(),
                "bytes": len(payload),
            },
            {"method": "bhavcopyReport", "date": trading_day.isoformat()},
            fetched_at=fetched_at,
        )
        return csv_path

    def _prices_for_day(self, trading_day: date) -> pd.DataFrame:
        if trading_day not in self._day_cache:
            csv_path = self._download_file(trading_day)
            response = pd.read_csv(csv_path, dtype={"FinInstrmId": "string"})
            self._day_cache[trading_day] = response
        return self._day_cache[trading_day]

    def get_daily_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        """Return BSE bars for a scrip code; absent exchange bars remain absent."""
        if end < start:
            raise ValueError("end must not be before start")
        calendar_path = Path(self.cfg.paths.data_interim) / "calendar" / "trading_days.parquet"
        if not calendar_path.exists():
            raise FileNotFoundError("Build the official trading calendar before reading bhavcopy")
        calendar = pd.read_parquet(calendar_path, columns=["date"])
        calendar_dates = pd.to_datetime(calendar["date"]).dt.date
        session_days = sorted(set(calendar_dates.loc[calendar_dates.between(start, end)]))
        frames = [
            parse_bhavcopy_prices(self._prices_for_day(day), ticker, day) for day in session_days
        ]
        result = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        return (
            result.loc[:, DAILY_PRICE_COLUMNS]
            if not result.empty
            else pd.DataFrame(columns=DAILY_PRICE_COLUMNS)
        )
