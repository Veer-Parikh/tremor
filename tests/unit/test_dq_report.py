"""Network-free tests for saved data quality summaries."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from tremor.common.io import write_state
from tremor.ingest.dq_report import render_dq_report, render_price_event_flags


def _write_parquet(root: Path, relative: str, frame: pd.DataFrame) -> None:
    destination = root / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(destination, index=False)


def test_dq_report_covers_tables_gaps_watermarks_and_latest_bhavcopy(cfg) -> None:  # type: ignore[no-untyped-def]
    interim = Path(cfg.paths.data_interim)
    _write_parquet(
        interim,
        "announcements/month=2026-11/part.parquet",
        pd.DataFrame(
            {
                "ann_id": ["ann-1", "ann-2"],
                "scrip_code": ["111111", "222222"],
                "dissemination_time_ist": [
                    "2026-11-27T09:05:00+05:30",
                    "2026-11-27T10:05:00+05:30",
                ],
            }
        ),
    )
    _write_parquet(
        interim,
        "master/ticker_map.parquet",
        pd.DataFrame(
            {
                "scrip_code": ["111111", "222222"],
                "price_ticker": ["FIXTURE.NS", None],
                "mapping_method": ["isin_nse", "none"],
                "no_price_source_reason": [None, "No unique NSE ISIN match"],
            }
        ),
    )
    _write_parquet(
        interim,
        "prices/ticker=111111/year=2026/part.parquet",
        pd.DataFrame(
            {
                "ticker": ["111111", "111111"],
                "date": [date(2026, 11, 27), date(2026, 11, 27)],
                "close": [10.0, 10.1],
                "source": ["yfinance", "yfinance"],
            }
        ),
    )
    _write_parquet(
        interim,
        "calendar/trading_days.parquet",
        pd.DataFrame({"date": [date(2026, 11, 27)]}),
    )
    _write_parquet(
        interim,
        "dq/price_event_flags.parquet",
        pd.DataFrame(
            {
                "ticker": ["111111"],
                "date": [date(2026, 11, 27)],
                "close_to_close_return": [-0.3],
                "flag_type": ["suspect_unadjusted"],
                "has_action_nearby": [False],
                "resolved": [False],
            }
        ),
    )
    write_state(Path(cfg.paths.announcement_state), {"last_completed_day": "2026-11-27"})
    reports = Path(cfg.paths.reports)
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "prices_crosscheck_20261127.md").write_text(
        "# Price-provider cross-check\n"
        "- **Status:** COMPLETE\n"
        "- **Secondary provider:** `bse_bhavcopy`\n"
        "- **Close comparisons:** 1\n",
        encoding="utf-8",
    )

    report = render_dq_report(cfg)

    assert "`interim/announcements`: 2 rows" in report
    assert "`interim/prices`: 2 rows" in report
    assert "2 duplicate rows" in report
    assert "Trading calendar: 1 dates; latest 2026-11-27." in report
    assert "Unresolved suspect_unadjusted flags: 1." in report
    assert "Companies with mapping_method=none: 1 / 2 (50.00%)." in report
    assert "No unique NSE ISIN match: 1 companies" in report
    assert "Announcements without matching price ticker: 1 rows (1 scrip codes)." in report
    assert "BSE announcements: 2026-11-27" in report
    assert "Latest BSE bhavcopy cross-check:" in report
    assert "- **Close comparisons:** 1" in report


def test_price_event_flags_show_resolved_and_unresolved(cfg) -> None:  # type: ignore[no-untyped-def]
    path = Path(cfg.paths.data_interim) / "dq" / "price_event_flags.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "ticker": ["111111", "222222"],
            "date": [date(2026, 11, 27), date(2026, 11, 28)],
            "close_to_close_return": [-0.3, 0.4],
            "flag_type": ["suspect_unadjusted", "action_related"],
            "has_action_nearby": [False, True],
            "resolved": [False, True],
        }
    ).to_parquet(path, index=False)

    output = render_price_event_flags(cfg)

    assert "111111 | 2026-11-27 | -30.00% | suspect_unadjusted | False | unresolved" in output
    assert "222222 | 2026-11-28 | 40.00% | action_related | True | resolved" in output
