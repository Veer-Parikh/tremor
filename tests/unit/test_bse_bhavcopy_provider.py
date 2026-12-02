"""Network-free tests for parsing observed BSE equity bhavcopy columns."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from tremor.ingest.providers.bse_bhavcopy_provider import (
    BSEBhavcopyProvider,
    parse_bhavcopy_prices,
)


def test_parse_bhavcopy_matches_scrip_code_and_keeps_unavailable_adjusted_close_null() -> None:
    source = pd.DataFrame(
        {
            "TradDt": ["2026-09-07"],
            "FinInstrmId": ["509631"],
            "OpnPric": ["265.00"],
            "HghPric": ["278.20"],
            "LwPric": ["255.00"],
            "ClsPric": ["274.05"],
            "TtlTradgVol": ["472225"],
        }
    )

    result = parse_bhavcopy_prices(source, "509631", date(2026, 9, 7))

    assert result.iloc[0]["close"] == 274.05
    assert result.iloc[0]["volume"] == 472225.0
    assert pd.isna(result.iloc[0]["adj_close"])


def test_parse_bhavcopy_rejects_missing_observed_fields() -> None:
    with pytest.raises(ValueError, match="missing observed fields"):
        parse_bhavcopy_prices(pd.DataFrame({"FinInstrmId": ["509631"]}), "509631", date(2026, 9, 7))


def test_provider_reads_cached_raw_file_without_forward_filling(
    cfg,  # type: ignore[no-untyped-def]
) -> None:
    day = date(2026, 11, 30)
    folder = Path(cfg.paths.data_raw) / "bhavcopy_bse" / f"date={day.isoformat()}" / "run=fixture"
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "TradDt": [day.isoformat()],
            "FinInstrmId": ["532149"],
            "OpnPric": [164.0],
            "HghPric": [167.2],
            "LwPric": [163.55],
            "ClsPric": [163.6],
            "TtlTradgVol": [371451],
        }
    ).to_csv(folder / "bhavcopy.CSV", index=False)
    calendar_path = Path(cfg.paths.data_interim) / "calendar" / "trading_days.parquet"
    calendar_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"date": [day]}).to_parquet(calendar_path, index=False)

    provider = BSEBhavcopyProvider(
        cfg,
        client_factory=lambda **_: (_ for _ in ()).throw(AssertionError("must use cached CSV")),
    )

    result = provider.get_daily_prices("532149", day, day)

    assert result["date"].tolist() == [day]
    assert result["close"].tolist() == [163.6]
