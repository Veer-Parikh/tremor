"""`tremor data`: F1-F6. Collect -> clean -> align -> label."""

from __future__ import annotations

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.core.timing import log_stage

log = get_logger(__name__)


def run(cfg: TremorConfig) -> None:
    with log_stage("data", start=str(cfg.data.start_date), end=str(cfg.data.end_date)):
        # Phase 1: ingest.announcements -> ingest.pdfs -> ingest.prices -> ingest.master
        # Phase 2: prep.clean -> prep.align -> prep.labels
        log.warning("data pipeline not implemented yet (Phases 1-2); skeleton run only")
