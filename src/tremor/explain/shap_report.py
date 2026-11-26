"""Global SHAP summary plus per-announcement explanations.

Phase: 6 | Requirements: F10
Contract (docs/architecture/data-contracts.md):
    In:   fitted model, feature matrix
    Out:  reports/figures/shap_*.png, artifacts/shap_values.parquet
    Rule: Explanations are computed from saved models; the dashboard only reads them.
"""

from __future__ import annotations

from pathlib import Path

from tremor.core.logging import get_logger

log = get_logger(__name__)


def global_shap_report(model: object, X: object, out_dir: Path) -> None:
    raise NotImplementedError("Phase 6")
