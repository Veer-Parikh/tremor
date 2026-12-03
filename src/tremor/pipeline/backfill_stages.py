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
from tremor.ingest.fundamentals import (
    IST,
    NSECache,
    collect_sectors,
    collect_shares,
    expected_share_quarters,
    share_listing_dates,
)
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
        sector_path = cfg.paths.data_interim / "sector" / "part.parquet"
        saved = pd.read_parquet(sector_path) if sector_path.exists() else pd.DataFrame()
        covered = (
            set(saved.loc[saved["snapshot_date"].ge(snapshot), "scrip_code"])
            if not saved.empty
            else set()
        )
        remaining = [(code, symbol) for code, symbol in companies if code not in covered]
        sectors = collect_sectors(cfg, remaining, snapshot=sector_day, cache=cache)
    finally:
        cache.session.close()
    filename = f"{cfg.fundamentals.shares_start_date}_{snapshot}.json"
    state = read_state(cfg.paths.artifacts / "state" / "shares_outstanding" / filename)
    failures = state.get("failed", {})
    codes = set(selected["scrip_code"])
    share_rows = shares.loc[shares["scrip_code"].isin(codes)]
    sector_rows = (
        sectors.loc[sectors["scrip_code"].isin(codes) & sectors["snapshot_date"].ge(snapshot)]
        .sort_values("snapshot_date")
        .drop_duplicates("scrip_code", keep="last")
    )
    errors = len(codes.intersection(failures)) + len(codes - set(sector_rows["scrip_code"]))
    detail = f"{len(share_rows)} share rows; {len(sector_rows)} sector rows"
    if canary:
        listing = share_listing_dates(cfg)
        lines = ["Symbol | Expected quarters | Fetched | Unavailable | Unresolved"]
        for code, symbol in companies:
            rows = share_rows.loc[share_rows["scrip_code"].eq(code)]
            expected = expected_share_quarters(cfg, listing.get(symbol), snapshot)
            fetched = expected & set(rows.loc[rows["shares"].notna(), "quarter_end"])
            unavailable = (expected - fetched) & set(
                rows.loc[rows["status"].eq("unavailable"), "quarter_end"]
            )
            missing = len(expected - fetched - unavailable)
            errors += missing + int(symbol not in listing)
            lines.append(
                f"{symbol} | {len(expected)} | {len(fetched)} | {len(unavailable)} | {missing}"
            )
        log.info("\n%s", "\n".join(lines))
        detail += "\n" + "\n".join(lines)
        errors += int(sector_rows["sector"].isna().sum())
    return StageResult(
        len(share_rows) + len(sector_rows),
        errors,
        detail,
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
    attached = selected["attachment_name"].fillna("").astype(str).str.strip().ne("")
    selected = selected.loc[attached]
    tier = [pdf_tier(row, cfg) == "1a" for row in selected.to_dict("records")]
    selected = selected.loc[tier]
    available = len(selected)
    if canary:
        selected = selected.sort_values("ann_id").head(cfg.backfill.canary_pdfs)
    result = collect_announcement_pdfs(
        cfg,
        selected,
        start=start,
        end=end,
        tier="1a",
        persist_universe=False,
    )
    ids = set(selected["ann_id"].astype(str))
    latest = result.manifest.loc[result.manifest["ann_id"].astype(str).isin(ids)]
    latest = latest.drop_duplicates("ann_id", keep="last")
    http_error = latest["status"].eq("http_error")
    unavailable = http_error & latest["http_status"].isin([404, 410])
    terminal = unavailable | latest["status"].isin(["not_pdf", "corrupt"])
    unresolved = len(ids) - len(latest) + int((http_error & ~unavailable).sum())
    terminal_count = int(terminal.sum())
    endpoint = (
        latest.loc[latest["status"].eq("ok"), "url_used"]
        .astype("string")
        .str.extract(r"(AttachHis|AttachLive)")[0]
        .value_counts()
        .to_dict()
    )
    extracted = result.extracted_text.loc[result.extracted_text["ann_id"].astype(str).isin(ids)]
    statuses = extracted["status"].value_counts().to_dict()
    for status in ("ok", "no_text", "too_large", "not_pdf", "http_error"):
        statuses.setdefault(status, 0)
    detail = (
        f"Available tier 1a attachments: {available}; extraction={statuses}; "
        f"endpoints={endpoint}; terminal errors={terminal_count}; unresolved={unresolved}"
    )
    if terminal_count / max(1, len(ids)) > cfg.backfill.pdf_terminal_failure_fraction:
        unresolved += terminal_count
    return StageResult(len(extracted), unresolved, detail)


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
            len(missing),
            f"{len(missing)} tickers without bars",
        )
    if stage == 5:
        return _pdfs(cfg, snapshot, canary)
    try:
        scope = _selected_companies(
            cfg, snapshot, cfg.backfill.canary_fundamentals_companies if canary else None
        )
    except (FileNotFoundError, ValueError):
        scope = None
    report = render_dq_report(cfg, company_scope=scope)
    log.info("%s", report)
    return StageResult(0, detail="Read-only DQ report written to the stage log")
