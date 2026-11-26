"""`tremor eval`: F10-F12. Calibration, SHAP, ablations, backtest, error slices."""

from __future__ import annotations

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.core.timing import log_stage

log = get_logger(__name__)


def run(cfg: TremorConfig) -> None:
    with log_stage("eval", cutoff=cfg.backtest.probability_cutoff):
        # Phase 6: validation.calibration, explain.*, backtest.*
        # Output must be generated, never hand-typed (N8): reports/results.csv
        log.warning("eval pipeline not implemented yet (Phase 6); skeleton run only")
