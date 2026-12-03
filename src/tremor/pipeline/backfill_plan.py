"""Compute offline request budgets for the Phase 1 backfill.

Phase: 1 | Requirements: F1-F4, N2, N3
In: validated configuration and the measured eligible-master estimate.
Out: request budgets, stage dependencies, and assumptions.
Rule: no requests or writes.
"""

from math import ceil

import pandas as pd

from tremor.common.io import read_state
from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger

log = get_logger(__name__)
_REAL_SHARES_REQUESTS_PER_SECOND = 0.66
_REAL_ANNOUNCEMENT_PAGES_PER_SECOND = 0.60
_PDF_SECONDS_PER_ATTACHMENT = 2.2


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
        weekdays * 18 + weekend_pages,
        round(
            weekdays * (18 * (1 - plan.results_week_share) + 25 * plan.results_week_share)
            + weekend_pages
        ),
        weekdays * 25 + weekend_pages,
    )


def _remaining_plan(
    cfg: TremorConfig, stages: dict[int, int], announcement_totals: tuple[int, int, int]
) -> list[str]:
    saved = read_state(cfg.paths.artifacts / "backfill" / "progress.json").get("stages", {})
    if not saved:
        return []

    def left(stage: int, planned: int) -> int:
        checkpoint = saved.get(str(stage), {})
        return (
            0
            if checkpoint.get("status") == "done"
            else max(0, planned - int(checkpoint.get("done", 0)))
        )

    shares = left(2, stages[2])
    pages = [left(3, total) for total in announcement_totals]
    pdfs = left(5, stages[5])
    share_hours = shares / _REAL_SHARES_REQUESTS_PER_SECOND / 3600
    page_hours = [count / _REAL_ANNOUNCEMENT_PAGES_PER_SECOND / 3600 for count in pages]
    pdf_hours = pdfs * _PDF_SECONDS_PER_ATTACHMENT / 3600
    master_hours = left(1, stages[1]) * cfg.data.request_delay_seconds / 3600
    price_checkpoint = saved.get("4", {})
    price_hours = 0.0
    if price_checkpoint.get("status") != "done":
        estimated_http = round(stages[4] * 104 / 53)
        price_hours = left(4, estimated_http) * (167.64 / 104) / 3600
    elapsed = [
        master_hours + max(share_hours, price_hours, hours + pdf_hours) for hours in page_hours
    ]

    def scenarios(values: list[float]) -> str:
        return " / ".join(f"{hours:.2f} h" for hours in values)

    return [
        "",
        "Remaining work from saved historical progress (read-only).",
        f"1. Master and mapping: {left(1, stages[1]):,} requests / {master_hours:.2f} h.",
        f"2. Shares and sector: {shares:,} requests / {share_hours:.2f} h at {_REAL_SHARES_REQUESTS_PER_SECOND:.2f} requests/s.",
        "3. Announcements low / blend / high: "
        f"{' / '.join(f'{count:,}' for count in pages)} pages; {scenarios(page_hours)} at {_REAL_ANNOUNCEMENT_PAGES_PER_SECOND:.2f} pages/s.",
        f"4. Prices: {price_hours:.2f} h remaining.",
        f"5. Tier 1a PDFs: {pdfs:,} attachments / {pdf_hours:.2f} h at {_PDF_SECONDS_PER_ATTACHMENT:.1f} s per attachment.",
        "6. DQ: local reads; final runtime varies with stored data.",
        f"Remaining wall clock low / blend / high: {scenarios(elapsed)}.",
        "Estimates subtract successful requests from the planning allowance. "
        "Cooldowns, fallback requests, and DQ runtime are additional.",
    ]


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
    seconds = {
        1: delay,
        2: 599.23 / 398,
        3: 418.34 / 261,
        4: 167.64 / 53,
        5: _PDF_SECONDS_PER_ATTACHMENT,
    }
    fixed = stages[1] * delay
    fundamentals = stages[2] * seconds[2]
    prices = stages[4] * seconds[4]
    pdfs = stages[5] * seconds[5]

    def wall(after: bool) -> str:
        totals = []
        for pages in (low, blend, high):
            announcements = pages * seconds[3]
            path = announcements + pdfs if after else max(announcements, pdfs)
            totals.append(f"{(fixed + max(fundamentals, prices, path)) / 3600:.2f} h")
        return " / ".join(totals)

    def budget(count: int, stage: int = 1) -> str:
        return f"{count:,} requests / {count * seconds[stage] / 3600:.2f} h"

    return "\n".join(
        [
            f"Backfill plan (offline). {delay:g} s configured spacing, with measured canary rates below.",
            f"Planning universe: {n:,} eligible active master companies in {cfg.universe.groups}, "
            f"excluding {cfg.universe.exclude_groups}, with a validated NSE ISIN match. Actual count comes from stage 1.",
            f"1. Master + all-status master + ticker map: {budget(stages[1])}. "
            f"{plan.bse_package_groups} groups x {len(cfg.master.statuses)} statuses, default-group calls, "
            "one NSE CSV and one BSE actions request.",
            f"2. Shares + sector: {budget(stages[2], 2)} at {seconds[2]:.3f} s/request. Shares {budget(n * (1 + quarters), 2)} "
            f"(one index + {quarters} quarterly XBRLs per company); sector {budget(n + 1, 2)} "
            "(one bulk file plus one quote per issuer as an upper allowance; bulk matches and caches reduce it). "
            "Off-cycle or revised filings may increase share requests; pre-listing quarters reduce them.",
            f"3. Announcements {cfg.data.start_date} to {cfg.data.end_date}: "
            f"low {budget(low, 3)}, {plan.results_week_share:.0%} results blend {budget(blend, 3)}, high {budget(high, 3)}. "
            f"{seconds[3]:.3f} s/page; {weekdays:,} weekdays at 18 quiet / 25 results "
            f"pages, plus {weekends:,} weekend days at {plan.weekend_announcement_pages} pages.",
            f"4. Prices {cfg.price_start_date} to {cfg.data.end_date}: "
            f"{n:,} stocks + {benchmarks} benchmarks, {batches} provider batches of at most {cfg.data.batch_size}. "
            f"{stages[4]:,} symbols / {prices / 3600:.2f} h at {seconds[4]:.3f} s/symbol; "
            "canary observed 104 HTTP calls for 53 symbols (about 4,574 if that ratio holds).",
            f"5. Tier 1a PDFs: {budget(stages[5], 5)} at 2.2 s per attachment. "
            "Saved-sample volume estimate; archive fallback adds requests.",
            "6. DQ report: 0 requests / 0.00 h.",
            "Schedule: 1 -> concurrent 2 (NSE), 3 (BSE API), 4 (Yahoo). "
            "5 (BSE files) starts after 3 succeeds; 6 waits for stages 2 through 5.",
            f"Wall clock low / blend / high, PDFs after stage 3: {wall(True)}.",
            f"Wall clock low / blend / high, hypothetical PDF streaming: {wall(False)}.",
            "Streaming estimate assumes a steady eligible feed and negligible startup lag; operational streaming is not enabled.",
            *_remaining_plan(cfg, stages, (low, blend, high)),
        ]
    )
