"""Typed, validated configuration (N2: config-driven runs).

Load once at the entry point with :func:`load_config` and pass the object down.
Library code must never read ``config.yaml`` or environment variables directly.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

DEFAULT_CONFIG_PATH = Path("config/config.yaml")


class _Strict(BaseModel):
    """Unknown keys are errors, objects are immutable once loaded."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class ProjectCfg(_Strict):
    name: str = "tremor"
    seed: int = 42


class PathsCfg(_Strict):
    data_raw: Path = Path("data/raw")
    data_interim: Path = Path("data/interim")
    data_processed: Path = Path("data/processed")
    artifacts: Path = Path("artifacts")
    reports: Path = Path("reports")
    logs: Path = Path("logs")


class DataCfg(_Strict):
    exchanges: list[Literal["BSE", "NSE"]] = ["BSE"]
    start_date: date
    end_date: date
    universe: str = "liquid_subset"
    price_source: Literal["yfinance", "bhavcopy"] = "yfinance"
    request_delay_seconds: float = Field(1.5, ge=0)
    max_retries: int = Field(3, ge=0)

    @model_validator(mode="after")
    def _check_range(self) -> DataCfg:
        if self.start_date >= self.end_date:
            raise ValueError("data.start_date must be before data.end_date")
        return self


class MarketCfg(_Strict):
    timezone: str = "Asia/Kolkata"
    close_time: str = "15:30"
    benchmark: str = "NIFTY500"


class LabelsCfg(_Strict):
    horizons_days: list[int] = [1, 5]
    threshold: float | None = None
    threshold_mode: Literal["fixed", "vol_scaled"] = "fixed"


class ValidationCfg(_Strict):
    scheme: Literal["expanding_walk_forward"] = "expanding_walk_forward"
    n_folds: int = Field(5, ge=2)
    min_train_days: int = Field(365, ge=1)
    purge_days: int = Field(5, ge=0)
    embargo_days: int = Field(5, ge=0)


class TextFeaturesCfg(_Strict):
    tfidf_max_features: int = 20000
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"


class FeaturesCfg(_Strict):
    text: TextFeaturesCfg = TextFeaturesCfg()


class BacktestCfg(_Strict):
    probability_cutoff: float = Field(0.6, ge=0, le=1)
    holding_period_days: int = Field(5, ge=1)
    cost_bps_per_side: float = Field(15, gt=0)  # > 0: costs are always on


class LoggingCfg(_Strict):
    level: str = "INFO"
    format: Literal["console", "json"] = "console"
    file: Path | None = Path("logs/tremor.log")
    rotate_mb: int = 10
    backups: int = 5


class TremorConfig(_Strict):
    project: ProjectCfg = ProjectCfg()
    paths: PathsCfg = PathsCfg()
    data: DataCfg
    market: MarketCfg = MarketCfg()
    labels: LabelsCfg = LabelsCfg()
    validation: ValidationCfg = ValidationCfg()
    features: FeaturesCfg = FeaturesCfg()
    backtest: BacktestCfg = BacktestCfg()
    logging: LoggingCfg = LoggingCfg()

    @model_validator(mode="after")
    def _purge_covers_horizon(self) -> TremorConfig:
        longest = max(self.labels.horizons_days)
        if self.validation.purge_days < longest:
            raise ValueError(
                f"validation.purge_days ({self.validation.purge_days}) must be >= the longest "
                f"label horizon ({longest}), otherwise train/test labels overlap (leakage, N1)."
            )
        return self


def load_config(path: str | Path | None = None) -> TremorConfig:
    """Load and validate config. Precedence: explicit path > $TREMOR_CONFIG > default.

    Environment overrides applied on top: TREMOR_LOG_LEVEL, TREMOR_LOG_FORMAT.
    """
    cfg_path = Path(path or os.environ.get("TREMOR_CONFIG") or DEFAULT_CONFIG_PATH)
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}

    log_section = raw.setdefault("logging", {})
    if level := os.environ.get("TREMOR_LOG_LEVEL"):
        log_section["level"] = level
    if fmt := os.environ.get("TREMOR_LOG_FORMAT"):
        log_section["format"] = fmt

    return TremorConfig.model_validate(raw)
