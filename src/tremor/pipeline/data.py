"""Run the Phase 1 data collectors in dependency order.

Phase: 1 | Requirements: F1-F4, N3, N4, N7
In: Validated configuration and an optional bounded announcement end date / price universe limit.
Out: Master, ticker map, announcements, prices, quality artifacts, and a DQ report.
Rule: Use configured sources and keep raw data immutable; never start training or labeling here.
"""

from __future__ import annotations

from datetime import date

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.core.timing import log_stage
from tremor.ingest.announcements import run_announcements
from tremor.ingest.dq_report import render_dq_report
from tremor.ingest.master import build_company_master, collect_corporate_actions
from tremor.ingest.prices import collect_prices
from tremor.ingest.ticker_mapping import build_latest_ticker_map

log = get_logger(__name__)


def run(
    cfg: TremorConfig,
    *,
    limit: int | None = None,
    end_date: date | None = None,
) -> str:
    """Run master, mapping, incremental announcements, incremental prices, then DQ report."""
    with log_stage("pipeline.data.master") as stage:
        master = build_company_master(cfg)
        stage["rows_out"] = len(master)
        actions = collect_corporate_actions(cfg, cfg.data.start_date, cfg.data.end_date)
        stage["corporate_actions"] = len(actions)

    with log_stage("pipeline.data.master_map") as stage:
        mapping = build_latest_ticker_map(cfg)
        stage["rows_out"] = len(mapping)
        stage["no_price_source"] = int(mapping["mapping_method"].eq("none").sum())

    with log_stage("pipeline.data.announcements", mode="incremental") as stage:
        announcement_run = run_announcements(
            cfg,
            mode="incremental",
            today=end_date,
        )
        stage["rows_in"] = announcement_run.rows_fetched
        stage["rows_out"] = announcement_run.new_rows_stored

    with log_stage("pipeline.data.prices", mode="incremental", limit=limit) as stage:
        prices = collect_prices(
            cfg,
            start=cfg.price_start_date,
            end=end_date or cfg.data.end_date,
            limit=limit,
            mode="incremental",
        )
        stage["rows_out"] = len(prices)
        stage["tickers"] = int(prices["ticker"].nunique()) if not prices.empty else 0

    with log_stage("pipeline.data.dq_report") as stage:
        report = render_dq_report(cfg)
        stage["characters"] = len(report)

    log.info(
        "Data pipeline completed",
        extra={
            "ctx": {
                "master_rows": len(master),
                "mapped_companies": len(mapping),
                "announcement_rows_fetched": announcement_run.rows_fetched,
                "announcement_rows_stored": announcement_run.new_rows_stored,
                "price_rows": len(prices),
                "price_limit": limit,
            }
        },
    )
    return report
