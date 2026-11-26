"""Data-zone helpers. Every stage reads and writes Parquet through these paths."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from tremor.core.config import TremorConfig

Zone = Literal["raw", "interim", "processed"]


def ensure_dirs(cfg: TremorConfig) -> None:
    """Create every configured output directory (raw is created, never modified)."""
    for p in cfg.paths.model_dump().values():
        Path(p).mkdir(parents=True, exist_ok=True)
    (Path(cfg.paths.reports) / "figures").mkdir(parents=True, exist_ok=True)


def table_path(cfg: TremorConfig, zone: Zone, table: str) -> Path:
    """Canonical Parquet location, e.g. ``table_path(cfg, "processed", "events")``."""
    zones: dict[str, Path] = {
        "raw": cfg.paths.data_raw,
        "interim": cfg.paths.data_interim,
        "processed": cfg.paths.data_processed,
    }
    if zone not in zones:
        raise ValueError(f"unknown zone {zone!r}; expected one of {sorted(zones)}")
    return Path(zones[zone]) / f"{table}.parquet"
