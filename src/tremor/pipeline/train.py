"""`tremor train`: F7-F9. Features -> walk-forward -> models -> reports/results.csv."""

from __future__ import annotations

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.core.timing import log_stage

log = get_logger(__name__)


def run(cfg: TremorConfig) -> None:
    with log_stage("train", n_folds=cfg.validation.n_folds, seed=cfg.project.seed):
        # Phase 3: features.structured + validation.walkforward + models.baselines
        # Phase 4: features.text
        # Phase 5: models.tree_scratch, gbm_scratch, boosted
        log.warning("train pipeline not implemented yet (Phases 3-5); skeleton run only")
