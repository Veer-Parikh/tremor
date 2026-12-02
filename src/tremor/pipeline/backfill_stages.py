"""Run individual Phase 1 stages with explicit historical scope.

Phase: 1 | Requirements: F1-F4, N3, N7
In: validated config, pinned master date, and canary selection.
Out: existing collectors' raw/interim data and stage counts.
Rule: canaries receive isolated paths from the runner.
"""

from dataclasses import dataclass
from datetime import date, datetime

import pandas as pd

from tremor.common.io import read_state
from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.ingest.announcements import run_announcements
from tremor.ingest.dq_report import render_dq_report
from tremor.ingest.fundamentals import IST, NSECache, collect_sectors, collect_shares
from tremor.ingest.master import build_company_master, collect_corporate_actions, valid_bse_groups
from tremor.ingest.pdfs import collect_announcement_pdfs, pdf_tier
from tremor.ingest.prices import collect_prices
from tremor.ingest.ticker_mapping import build_ticker_map
from tremor.ingest.universe import _atomic_parquet, _read_announcements

log = get_logger(__name__)


@dataclass(frozen=True)
class StageResult:
    rows: int
    errors: int = 0
    detail: str | None = None


def eligible_master(cfg: TremorConfig, snapshot: date, *, rebuild: bool = False) -> pd.DataFrame:
    frozen = cfg.paths.artifacts / "backfill_eligible" / f"{snapshot}.parquet"
    if frozen.exists() and not rebuild:
        return pd.read_parquet(frozen)
    master = pd.read_parquet(cfg.paths.data_interim / "master" / "securities.parquet")
    group = master["group"].str.upper()
    mask = (
        pd.to_datetime(master["snapshot_date"]).dt.date.eq(snapshot)
        & master["status"].str.lower().eq("active")
        & group.isin([group.upper() for group in cfg.universe.groups])
        & ~group.isin([group.upper() for group in cfg.universe.exclude_groups])
    )
    codes = set(master.loc[mask, "scrip_code"].astype(str))
    mapping = pd.read_parquet(cfg.paths.data_interim / "master" / "ticker_map.parquet")
    mapped = mapping.loc[
        mapping["scrip_code"].astype(str).isin(codes)
        & mapping["mapping_method"].eq("isin_nse")
        & mapping["validated"].eq(True)
        & mapping["nse_symbol"].fillna("").str.strip().ne(""),
        ["scrip_code", "nse_symbol"],
    ].copy()
    mapped["scrip_code"] = mapped["scrip_code"].astype(str)
    result = mapped.drop_duplicates("scrip_code").sort_values("scrip_code")
    if rebuild:
        _atomic_parquet(result, frozen)
    return result


def _selected_companies(cfg: TremorConfig, snapshot: date, limit: int | None) -> pd.DataFrame:
    companies = eligible_master(cfg, snapshot)
    if limit is not None and len(companies) >= limit:
        companies = companies.sample(n=limit, random_state=cfg.project.seed).sort_values(
            "scrip_code"
        )
    if companies.empty or (limit is not None and len(companies) < limit):
        raise ValueError(f"Need {limit or 'eligible'} mapped companies; found {len(companies)}")
    return companies


def _fundamentals(cfg: TremorConfig, snapshot: date, canary: bool) -> StageResult:
    selected = _selected_companies(
        cfg, snapshot, cfg.backfill.canary_fundamentals_companies if canary else None
    )
    companies = [(str(row.scrip_code), str(row.nse_symbol)) for row in selected.itertuples()]
    cache = NSECache(cfg)
    try:
        shares = collect_shares(cfg, companies, snapshot=snapshot, cache=cache)
        sector_day = datetime.now(IST).date()
        sectors = collect_sectors(cfg, companies, snapshot=sector_day, cache=cache)
    finally:
        cache.session.close()
    filename = f"{cfg.fundamentals.shares_start_date}_{snapshot}.json"
    state = read_state(cfg.paths.artifacts / "state" / "shares_outstanding" / filename)
    failures = state.get("failed", {})
    codes = set(selected["scrip_code"])
    share_rows = shares.loc[shares["scrip_code"].isin(codes)]
    sector_rows = sectors.loc[
        sectors["scrip_code"].isin(codes) & sectors["snapshot_date"].eq(sector_day)
    ]
    errors = len(codes.intersection(failures)) + len(codes - set(sector_rows["scrip_code"]))
    if canary:
        errors += len(codes - set(share_rows["scrip_code"])) + int(
            sector_rows["sector"].isna().sum()
        )
    return StageResult(
        len(share_rows) + len(sector_rows),
        errors,
        f"{len(share_rows)} share rows; {len(sector_rows)} sector rows",
    )


def _pdfs(cfg: TremorConfig, snapshot: date, canary: bool) -> StageResult:
    frame = _read_announcements(cfg)
    start, end = (
        (cfg.backfill.canary_start_date, cfg.backfill.canary_end_date)
        if canary
        else (cfg.data.start_date, cfg.data.end_date)
    )
    companies = eligible_master(cfg, snapshot)
    days = pd.to_datetime(frame["dissemination_time_ist"]).dt.date
    selected = frame.loc[
        days.between(start, end) & frame["scrip_code"].astype(str).isin(companies["scrip_code"])
    ]
    if canary:
        attached = selected["attachment_name"].fillna("").astype(str).str.strip().ne("")
        selected = selected.loc[attached]
        tier = [pdf_tier(row, cfg) == "1a" for row in selected.to_dict("records")]
        selected = selected.loc[tier].sort_values("ann_id").head(cfg.backfill.canary_pdfs)
    shortage = max(0, cfg.backfill.canary_pdfs - len(selected)) if canary else 0
    result = collect_announcement_pdfs(
        cfg,
        selected,
        start=start,
        end=end,
        tier="1a",
        persist_universe=False,
    )
    latest = result.manifest.drop_duplicates("ann_id", keep="last")
    terminal = latest["status"].isin(["http_error", "not_pdf", "corrupt"])
    errors = int(terminal.sum())
    return StageResult(
        len(result.extracted_text),
        errors + shortage if canary else 0,
        f"{errors} terminal attachment errors; {shortage} fewer than the canary attachment target",
    )


def execute_stage(stage: int, cfg: TremorConfig, snapshot: date, canary: bool) -> StageResult:
    if stage == 1:
        if not canary:
            build_company_master(cfg, snapshot_date=snapshot)
        master = build_company_master(
            cfg,
            snapshot_date=snapshot,
            groups=cfg.universe.groups if canary else list(valid_bse_groups()),
        )
        mapping = build_ticker_map(cfg, master)
        actions = collect_corporate_actions(
            cfg,
            cfg.backfill.canary_start_date if canary else cfg.price_start_date,
            cfg.backfill.canary_end_date if canary else cfg.data.end_date,
        )
        count = len(eligible_master(cfg, snapshot, rebuild=True))
        return StageResult(
            len(master) + len(mapping) + len(actions),
            int(count == 0),
            f"{count:,} eligible master companies",
        )
    if stage == 2:
        return _fundamentals(cfg, snapshot, canary)
    if stage == 3:
        run_cfg = cfg
        if canary:
            run_cfg = cfg.model_copy(
                update={
                    "data": cfg.data.model_copy(
                        update={
                            "start_date": cfg.backfill.canary_start_date,
                            "end_date": cfg.backfill.canary_end_date,
                        }
                    )
                }
            )
        summary = run_announcements(run_cfg, "backfill")
        errors = sum(day.status not in {"completed", "skipped"} for day in summary.days)
        if (
            canary
            and not summary.rows_fetched
            and not all(day.status == "skipped" for day in summary.days)
        ):
            errors += 1
        return StageResult(
            summary.new_rows_stored, errors, f"{summary.pages} pages; {summary.retries} retries"
        )
    if stage == 4:
        selected = _selected_companies(
            cfg, snapshot, cfg.backfill.canary_price_companies if canary else None
        )
        frame = collect_prices(
            cfg, tickers=selected["scrip_code"].tolist(), mode="backfill", prefer_nse_isin=True
        )
        expected = set(selected["scrip_code"]) | {cfg.market.benchmark, *cfg.market.benchmarks}
        missing = expected - set(frame["ticker"].astype(str))
        return StageResult(
            len(frame),
            len(missing) if canary else int(frame.empty),
            f"{len(missing)} tickers without bars",
        )
    if stage == 5:
        return _pdfs(cfg, snapshot, canary)
    report = render_dq_report(
        cfg,
        company_scope=_selected_companies(
            cfg, snapshot, cfg.backfill.canary_fundamentals_companies if canary else None
        ),
    )
    log.info("%s", report)
    return StageResult(0, detail="Read-only DQ report written to the stage log")
