"""Network-free tests for configured announcement-universe selection and coverage."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from tremor.core.config import TremorConfig
from tremor.ingest.universe import (
    build_in_universe_announcements,
    group_announcement_stats,
)


def _configured(cfg: TremorConfig, *, groups: list[str], require_nse: bool) -> TremorConfig:
    return cfg.model_copy(
        update={
            "universe": cfg.universe.model_copy(
                update={"groups": groups, "require_nse_listing": require_nse}
            )
        }
    )


def _announcements() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "ann_id": ["a1", "a2", "b1", "missing"],
            "scrip_code": ["100", "100", "200", "999"],
            "dissemination_time_ist": pd.to_datetime(
                [
                    "2026-11-24T10:00:00+05:30",
                    "2026-11-30T10:00:00+05:30",
                    "2026-11-26T10:00:00+05:30",
                    "2026-11-26T10:00:00+05:30",
                ]
            ),
        }
    )


def _master() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "scrip_code": ["100", "200", "300"],
            "group": ["A", "B", "X"],
            "snapshot_date": [date(2026, 12, 1)] * 3,
        }
    )


def _mapping() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "scrip_code": ["100", "200", "300"],
            "nse_symbol": ["AAA", "BBB", None],
            "mapping_method": ["isin_nse", "symbol_fallback", "none"],
        }
    )


def test_in_universe_filter_keeps_complete_source_and_applies_both_filters(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _configured(cfg, groups=["A", "B"], require_nse=True)
    announcements = _announcements()

    selected = build_in_universe_announcements(
        cfg,
        announcements,
        _master(),
        _mapping(),
        start=date(2026, 11, 25),
        end=date(2026, 11, 30),
    )

    assert selected["ann_id"].tolist() == ["b1", "a2"]
    assert selected["group"].tolist() == ["B", "A"]
    assert len(announcements) == 4
    assert (Path(cfg.paths.data_interim) / "announcements" / "in_universe.parquet").exists()


def test_group_stats_report_unknown_codes_and_isin_coverage() -> None:
    stats, unknown = group_announcement_stats(
        _announcements(), _master(), _mapping(), groups=["A", "B", "X", "Z"]
    )

    group_a = stats.loc[stats["group"] == "A"].iloc[0]
    group_b = stats.loc[stats["group"] == "B"].iloc[0]
    assert group_a["companies_in_master"] == 1
    assert group_a["announcement_rows"] == 2
    assert group_a["share_with_nse_isin_match"] == 1.0
    assert group_b["announcement_rows"] == 1
    assert group_b["share_with_nse_isin_match"] == 0.0
    assert stats.loc[stats["group"] == "Z", "companies_in_master"].iloc[0] == 0
    assert unknown == ["999"]


def test_in_universe_can_include_bse_only_companies(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _configured(cfg, groups=["X"], require_nse=False)
    announcement = _announcements().iloc[[3]].copy()
    announcement.loc[:, "scrip_code"] = "300"
    announcement.loc[:, "ann_id"] = "x1"

    selected = build_in_universe_announcements(
        cfg,
        announcement,
        _master(),
        ticker_map=_mapping(),
    )

    assert selected["ann_id"].tolist() == ["x1"]
