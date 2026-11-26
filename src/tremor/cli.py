"""Single entry point: ``tremor data | train | eval | info`` (F14).

The CLI is the only place that loads config, sets up logging and seeds randomness.
Everything below it receives a validated :class:`TremorConfig`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from tremor import __version__
from tremor.core.config import TremorConfig, load_config
from tremor.core.logging import get_logger, setup_logging
from tremor.core.paths import ensure_dirs
from tremor.core.seeds import set_global_seed
from tremor.pipeline import data as data_stage
from tremor.pipeline import evaluate as eval_stage
from tremor.pipeline import train as train_stage

app = typer.Typer(add_completion=False, no_args_is_help=True, help=__doc__)
log = get_logger(__name__)

ConfigOpt = Annotated[
    Path | None,
    typer.Option("--config", "-c", help="Path to config.yaml (default: $TREMOR_CONFIG)"),
]


def _bootstrap(config: Path | None) -> TremorConfig:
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
def data(config: ConfigOpt = None) -> None:
    """Collect, clean, align and label (Phases 1-2)."""
    data_stage.run(_bootstrap(config))


@app.command()
def train(config: ConfigOpt = None) -> None:
    """Build features and train every model inside walk-forward folds (Phases 3-5)."""
    train_stage.run(_bootstrap(config))


@app.command("eval")
def evaluate(config: ConfigOpt = None) -> None:
    """Calibrate, explain, ablate and backtest; write reports/results.csv (Phase 6)."""
    eval_stage.run(_bootstrap(config))


@app.command()
def info(config: ConfigOpt = None) -> None:
    """Print the resolved configuration."""
    cfg = _bootstrap(config)
    typer.echo(cfg.model_dump_json(indent=2))


if __name__ == "__main__":
    app()
