"""Compute offline request budgets for the Phase 1 backfill.

Phase: 1 | Requirements: F1-F4, N2, N3
In: validated configuration and the measured eligible-master estimate.
Out: request budgets, stage dependencies, and assumptions.
Rule: no requests or writes.
"""

from math import ceil

import pandas as pd

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger

log = get_logger(__name__)


def request_budgets(cfg: TremorConfig, *, canary: bool = False) -> dict[int, int]:
    plan = cfg.backfill
    n = plan.canary_fundamentals_companies if canary else plan.eligible_master_companies
    quarters = len(pd.date_range(cfg.fundamentals.shares_start_date, cfg.data.end_date, freq="QE"))
    benchmarks = len({cfg.market.benchmark, *cfg.market.benchmarks})
    announcements = announcement_budgets(cfg)[1]
    master = (plan.bse_package_groups + 1) * len(cfg.master.statuses) + 2
    canary_dates = pd.date_range(plan.canary_start_date, plan.canary_end_date)
    canary_weekdays = int((canary_dates.day_of_week < 5).sum())
    canary_weekends = len(canary_dates) - canary_weekdays if cfg.data.include_weekends else 0
    return {
        1: len(cfg.universe.groups) * len(cfg.master.statuses) + 2 if canary else master,
        2: n * (quarters + 2) + 1,
        3: canary_weekdays * plan.weekday_announcement_pages
        + canary_weekends * plan.weekend_announcement_pages
        if canary
        else announcements,
        4: (plan.canary_price_companies if canary else n) + benchmarks,
        5: plan.canary_pdfs if canary else plan.tier1a_projected_pdfs,
        6: 0,
    }


def blended_weekday_pages(cfg: TremorConfig) -> float:
    plan = cfg.backfill
    return plan.weekday_announcement_pages * (1 - plan.results_week_share) + (
        plan.results_weekday_pages * plan.results_week_share
    )


def announcement_days(cfg: TremorConfig) -> tuple[int, int]:
    days = pd.date_range(cfg.data.start_date, cfg.data.end_date)
    weekdays = int((days.day_of_week < 5).sum())
    return weekdays, len(days) - weekdays if cfg.data.include_weekends else 0


def announcement_budgets(cfg: TremorConfig) -> tuple[int, int, int]:
    weekdays, weekends = announcement_days(cfg)
    plan = cfg.backfill
    weekend_pages = weekends * plan.weekend_announcement_pages
    return (
        weekdays * plan.weekday_announcement_pages + weekend_pages,
        round(weekdays * blended_weekday_pages(cfg) + weekend_pages),
        weekdays * plan.results_weekday_pages + weekend_pages,
    )


def render_backfill_plan(cfg: TremorConfig) -> str:
    n = cfg.backfill.eligible_master_companies
    plan = cfg.backfill
    delay = cfg.data.request_delay_seconds
    stages = request_budgets(cfg)
    low, blend, high = announcement_budgets(cfg)
    weekdays, weekends = announcement_days(cfg)
    quarters = len(pd.date_range(cfg.fundamentals.shares_start_date, cfg.data.end_date, freq="QE"))
    benchmarks = stages[4] - n
    batches = ceil(stages[4] / cfg.data.batch_size)

    def budget(count: int) -> str:
        return f"{count:,} requests / {count * delay / 3600:.2f} h"

    return "\n".join(
        [
            f"Backfill plan (offline). {delay:g} s spacing; excludes retries, transfer and parsing.",
            f"Planning universe: {n:,} eligible active master companies in {cfg.universe.groups}, "
            f"excluding {cfg.universe.exclude_groups}, with a validated NSE ISIN match. Actual count comes from stage 1.",
            f"1. Master + all-status master + ticker map: {budget(stages[1])}. "
            f"{plan.bse_package_groups} groups x {len(cfg.master.statuses)} statuses, default-group calls, "
            "one NSE CSV and one BSE actions request.",
            f"2. Shares + sector: {budget(stages[2])}. Shares {budget(n * (1 + quarters))} "
            f"(one index + {quarters} quarterly XBRLs per company); sector {budget(n + 1)} "
            "(one bulk file plus one quote per issuer as an upper allowance; bulk matches and caches reduce it). "
            "Off-cycle or revised filings may increase share requests; pre-listing quarters reduce them.",
            f"3. Announcements {cfg.data.start_date} to {cfg.data.end_date}: "
            f"low {budget(low)}, {plan.results_week_share:.0%} results blend {budget(blend)}, high {budget(high)}. "
            f"{weekdays:,} weekdays at {plan.weekday_announcement_pages} quiet / {plan.results_weekday_pages} results "
            f"pages, plus {weekends:,} weekend days at {plan.weekend_announcement_pages} pages.",
            f"4. Prices {cfg.price_start_date} to {cfg.data.end_date}: "
            f"{n:,} stocks + {benchmarks} benchmarks, {batches} provider batches of at most {cfg.data.batch_size}. "
            f"Illustrative one-chart-per-symbol budget {budget(stages[4])}; Yahoo can issue extra HTTP calls.",
            f"5. Tier 1a PDFs: {budget(stages[5])} at one request per attachment. "
            "Saved-sample volume estimate; archive fallback adds requests.",
            "6. DQ report: 0 requests / 0.00 h.",
            "Schedule: 1 -> concurrent 2 (NSE), 3 (BSE API), 4 (Yahoo). "
            "5 (BSE files) starts after 3 succeeds; 6 waits for stages 2 through 5.",
        ]
    )
