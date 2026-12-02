"""Single entry point: ``tremor data | train | eval | info`` (F14).

The CLI is the only place that loads config, sets up logging and seeds randomness.
Everything below it receives a validated :class:`TremorConfig`.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from datetime import date
from math import isfinite
from pathlib import Path
from typing import Annotated, Literal

import typer

from tremor import __version__
from tremor.core.config import TremorConfig, load_config
from tremor.core.logging import get_logger, setup_logging
from tremor.core.paths import ensure_dirs
from tremor.core.seeds import set_global_seed
from tremor.ingest.announcements import run_announcements
from tremor.ingest.dq_report import render_dq_report, render_price_event_flags
from tremor.ingest.fundamentals import (
    IST,
    NSECache,
    collect_sectors,
    collect_shares,
    fundamental_companies,
)
from tremor.ingest.master import (
    build_company_master,
    collect_corporate_actions,
    valid_bse_groups,
)
from tremor.ingest.pdfs import PDFTier, collect_announcement_pdfs
from tremor.ingest.price_crosscheck import run_price_crosscheck
from tremor.ingest.prices import collect_prices
from tremor.ingest.ticker_mapping import build_latest_ticker_map
from tremor.pipeline import data as data_stage
from tremor.pipeline import evaluate as eval_stage
from tremor.pipeline import train as train_stage
from tremor.pipeline.backfill_plan import render_backfill_plan
from tremor.pipeline.backfill_runner import (
    render_backfill_status,
    render_canary_table,
    run_backfill,
)

app = typer.Typer(add_completion=False, no_args_is_help=True, help=__doc__)
ingest_app = typer.Typer(add_completion=False, no_args_is_help=True)
master_app = typer.Typer(add_completion=False, no_args_is_help=True)
prices_app = typer.Typer(add_completion=False, no_args_is_help=True)
dq_app = typer.Typer(add_completion=False, no_args_is_help=True)
backfill_app = typer.Typer(add_completion=False, no_args_is_help=True)
log = get_logger(__name__)

ConfigOpt = Annotated[
    Path | None,
    typer.Option("--config", "-c", help="Path to config.yaml (default: $TREMOR_CONFIG)"),
]
IngestMode = Literal["backfill", "incremental"]


def bootstrap(config: Path | None) -> TremorConfig:
    """Load config and initialize the shared runtime for CLI entry points."""
    cfg = load_config(config)
    run_id = setup_logging(
        level=cfg.logging.level,
        fmt=cfg.logging.format,
        log_file=cfg.logging.file,
        rotate_mb=cfg.logging.rotate_mb,
        backups=cfg.logging.backups,
    )
    ensure_dirs(cfg)
    set_global_seed(cfg.project.seed)
    log.info("tremor %s run %s", __version__, run_id, extra={"ctx": {"seed": cfg.project.seed}})
    return cfg


@app.command()
def data(
    limit: Annotated[
        int | None, typer.Option("--limit", min=1, help="Limit price collection to N companies")
    ] = None,
    end_date: Annotated[
        date | None, typer.Option("--end-date", help="Bound announcements and prices to this date")
    ] = None,
    config: ConfigOpt = None,
) -> None:
    """Run master, mapping, incremental ingestion, and DQ reporting (Phase 1)."""
    report = data_stage.run(bootstrap(config), limit=limit, end_date=end_date)
    typer.echo(report)


@app.command()
def train(config: ConfigOpt = None) -> None:
    """Build features and train every model inside walk-forward folds (Phases 3-5)."""
    train_stage.run(bootstrap(config))


@app.command("eval")
def evaluate(config: ConfigOpt = None) -> None:
    """Calibrate, explain, ablate and backtest; write reports/results.csv (Phase 6)."""
    eval_stage.run(bootstrap(config))


@app.command()
def info(config: ConfigOpt = None) -> None:
    """Print the resolved configuration."""
    cfg = bootstrap(config)
    typer.echo(cfg.model_dump_json(indent=2))


@ingest_app.command("announcements")
def ingest_announcements(
    mode: Annotated[IngestMode, typer.Option("--mode", help="backfill or incremental")],
    force: Annotated[
        bool, typer.Option("--force", help="Re-fetch completed backfill days")
    ] = False,
    end_date: Annotated[
        date | None, typer.Option("--end-date", help="Inclusive. Backfills default to config end.")
    ] = None,
    config: ConfigOpt = None,
) -> None:
    """Backfill or incrementally collect BSE announcements."""
    cfg = bootstrap(config)
    if end_date is not None and end_date < cfg.data.start_date:
        raise typer.BadParameter("Must be on or after data.start_date", param_hint="--end-date")
    run_announcements(cfg, mode=mode, force=force, end=end_date)


@ingest_app.command("master")
def ingest_master(config: ConfigOpt = None) -> None:
    """Fetch or reuse BSE security groups and configured corporate actions."""
    cfg = bootstrap(config)
    frame = build_company_master(cfg)
    actions = collect_corporate_actions(cfg, cfg.data.start_date, cfg.data.end_date)
    typer.echo(f"Master snapshot rows: {len(frame)}; corporate actions: {len(actions)}")


@ingest_app.command("master-all-groups")
def ingest_master_all_groups(config: ConfigOpt = None) -> None:
    """Fetch or reuse every security group accepted by the installed BSE library."""
    cfg = bootstrap(config)
    groups = valid_bse_groups()
    frame = build_company_master(cfg, groups=list(groups))
    typer.echo(f"Master snapshot rows: {len(frame)}; groups: {', '.join(groups)}")


@ingest_app.command("pdfs")
def ingest_pdfs(
    start_date: Annotated[
        date | None, typer.Option("--start-date", help="Inclusive announcement date")
    ] = None,
    end_date: Annotated[
        date | None, typer.Option("--end-date", help="Inclusive announcement date")
    ] = None,
    tier: Annotated[PDFTier, typer.Option("--tier", help="PDF priority tier")] = "1a",
    config: ConfigOpt = None,
) -> None:
    """Download and extract PDFs for stored in-universe announcements."""
    result = collect_announcement_pdfs(
        bootstrap(config),
        start=start_date,
        end=end_date,
        tier=tier,
    )
    manifest_counts = result.manifest["status"].value_counts().to_dict()
    text_counts = result.extracted_text["status"].value_counts().to_dict()
    typer.echo(
        f"Announcements in universe: {result.announcements}; "
        f"manifest statuses: {manifest_counts}; extraction statuses: {text_counts}"
    )


@ingest_app.command("prices")
def ingest_prices(
    mode: Annotated[IngestMode, typer.Option("--mode", help="backfill or incremental")],
    limit: Annotated[
        int | None, typer.Option("--limit", min=1, help="Limit price collection to N companies")
    ] = None,
    start_date: Annotated[
        date | None, typer.Option("--start-date", help="Inclusive start date override")
    ] = None,
    end_date: Annotated[
        date | None, typer.Option("--end-date", help="Inclusive end date override")
    ] = None,
    config: ConfigOpt = None,
) -> None:
    """Backfill or incrementally refresh stock and configured benchmark prices."""
    cfg = bootstrap(config)
    prices = collect_prices(
        cfg,
        start=start_date or cfg.price_start_date,
        end=end_date or cfg.data.end_date,
        limit=limit,
        mode=mode,
    )
    typer.echo(
        f"Price collection complete: {len(prices)} rows, "
        f"{prices['ticker'].nunique() if not prices.empty else 0} tickers"
    )


@ingest_app.command("fundamentals")
def ingest_fundamentals(
    kind: Annotated[Literal["shares", "sector"], typer.Option("--kind")],
    symbol: Annotated[list[str] | None, typer.Option("--symbol")] = None,
    snapshot: Annotated[date | None, typer.Option("--snapshot-date")] = None,
    config: ConfigOpt = None,
) -> None:
    """Collect dated shares or current sectors for saved in-universe NSE identities."""
    cfg = bootstrap(config)
    rows = fundamental_companies(cfg).dropna(subset=["nse_symbol"])
    if symbol:
        rows = rows.loc[rows["nse_symbol"].isin(symbol)]
    companies = [(str(row.scrip_code), str(row.nse_symbol)) for row in rows.itertuples()]
    if not companies:
        raise typer.BadParameter("No saved in-universe companies match the selection")
    from datetime import datetime

    day = snapshot or datetime.now(IST).date()
    collector = collect_shares if kind == "shares" else collect_sectors
    cache = NSECache(cfg)
    try:
        frame = collector(cfg, companies, snapshot=day, cache=cache)
    finally:
        cache.session.close()
    typer.echo(f"{kind}: {len(companies):,} requested companies; {len(frame):,} saved records")


@backfill_app.command("plan")
def backfill_plan(config: ConfigOpt = None) -> None:
    """Print a historical backfill request budget without running any stages."""
    typer.echo(render_backfill_plan(load_config(config)))


@backfill_app.command("status")
def backfill_status(
    canary: Annotated[bool, typer.Option("--canary")] = False,
    config: ConfigOpt = None,
) -> None:
    """Read saved progress without acquiring a collector lock."""
    typer.echo(render_backfill_status(load_config(config), canary))


@backfill_app.command("run")
def backfill_run(
    stage: Annotated[Literal["1", "2", "3", "4", "5", "6", "all"], typer.Option("--stage")],
    canary: Annotated[bool, typer.Option("--canary")] = False,
    canary_first: Annotated[bool, typer.Option("--canary-first")] = False,
    max_hours: Annotated[float | None, typer.Option("--max-hours", min=0.0001)] = None,
    config: ConfigOpt = None,
) -> None:
    """Run explicit historical stages, or their isolated canary equivalents."""
    if canary and canary_first:
        raise typer.BadParameter("Choose --canary or --canary-first")
    if max_hours is not None and not isfinite(max_hours):
        raise typer.BadParameter("Use a finite time budget", param_hint="--max-hours")
    cfg = load_config(config)
    setup_logging(level=cfg.logging.level, fmt=cfg.logging.format)
    for handler in logging.getLogger("tremor").handlers:
        handler.setLevel(logging.WARNING)
    selected = None if stage == "all" else int(stage)
    deadline = time.monotonic() + max_hours * 3600 if max_hours is not None else None
    try:
        if canary or canary_first:
            passed = run_backfill(
                cfg,
                None if canary_first else selected,
                canary=True,
                deadline=deadline,
                emit=typer.echo,
            )
            typer.echo(render_canary_table(cfg))
            if not passed:
                raise typer.Exit(1)
            if canary:
                return
            typer.echo("All canary stages passed. Starting the requested historical stages.")
        if not run_backfill(cfg, selected, deadline=deadline, emit=typer.echo):
            raise typer.Exit(1)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc


app.add_typer(backfill_app, name="backfill")
app.add_typer(ingest_app, name="ingest")


@master_app.command("map")
def master_map(config: ConfigOpt = None) -> None:
    """Build the ISIN-based ticker map and print its coverage."""
    mapping = build_latest_ticker_map(bootstrap(config))
    method_counts = Counter(mapping["mapping_method"].astype(str))
    missing = mapping.loc[mapping["mapping_method"].astype(str).eq("none")]
    percent = len(missing) / len(mapping) * 100 if len(mapping) else 0.0
    typer.echo(f"Companies mapped: {len(mapping)}")
    for method, count in sorted(method_counts.items()):
        typer.echo(f"  {method}: {count}")
    typer.echo(f"Companies with no price source: {len(missing)} ({percent:.2f}%)")
    if "no_price_source_reason" in missing:
        reasons = missing["no_price_source_reason"].fillna("reason not recorded")
        for reason, count in reasons.astype(str).value_counts().head(5).items():
            typer.echo(f"  {reason}: {count}")


app.add_typer(master_app, name="master")


@prices_app.command("crosscheck")
def prices_crosscheck(
    sample: Annotated[int, typer.Option("--sample", min=1, help="Random company sample size")] = 30,
    days: Annotated[
        int, typer.Option("--days", min=1, help="Recent comparison window length")
    ] = 30,
    secondary: Annotated[
        Literal["indianapi", "bse_bhavcopy"] | None,
        typer.Option("--secondary", help="Secondary provider to compare against"),
    ] = None,
    config: ConfigOpt = None,
) -> None:
    """Compare recent close prices from the active and secondary providers."""
    artifacts = run_price_crosscheck(
        bootstrap(config), sample=sample, days=days, secondary=secondary
    )
    typer.echo(f"{artifacts.status}: {artifacts.summary_path}")
    typer.echo(f"Details: {artifacts.details_path}")


app.add_typer(prices_app, name="prices")


@dq_app.command("report")
def dq_report(config: ConfigOpt = None) -> None:
    """Print saved table coverage, quality, mapping, and watermark summaries."""
    typer.echo(render_dq_report(bootstrap(config)))


@dq_app.command("flags")
def dq_flags(config: ConfigOpt = None) -> None:
    """List saved price-event flags and their resolved status."""
    typer.echo(render_price_event_flags(bootstrap(config)))


app.add_typer(dq_app, name="dq")


if __name__ == "__main__":
    app()
