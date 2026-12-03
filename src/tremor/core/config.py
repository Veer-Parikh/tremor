"""Typed, validated configuration (N2: config-driven runs).

Load once at the entry point with :func:`load_config` and pass the object down.
Library code must never read ``config.yaml`` or environment variables directly.
"""

from __future__ import annotations

import os
from datetime import date, time, timedelta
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
    bse_downloads: Path = Path("artifacts/bse_downloads")
    announcement_state: Path = Path("artifacts/state/announcements.json")
    artifacts: Path = Path("artifacts")
    reports: Path = Path("reports")
    logs: Path = Path("logs")


class DataCfg(_Strict):
    exchanges: list[Literal["BSE", "NSE"]] = ["BSE"]
    start_date: date
    end_date: date
    include_weekends: bool = False
    universe: str = "announcements"
    price_source: Literal["yfinance", "indianapi", "bhavcopy"] = "yfinance"
    request_delay_seconds: float = Field(1.5, ge=0)
    max_retries: int = Field(3, ge=0)
    retry_initial_wait_seconds: float = Field(1.0, ge=0)
    retry_max_wait_seconds: float = Field(30.0, gt=0)
    retry_jitter_seconds: float = Field(1.0, ge=0)
    request_timeout_seconds: float = Field(30.0, gt=0)
    batch_size: int = Field(100, ge=1)
    backfill_order: Literal["oldest_first", "newest_first"] = "oldest_first"

    @model_validator(mode="after")
    def _check_range(self) -> DataCfg:
        if self.start_date >= self.end_date:
            raise ValueError("data.start_date must be before data.end_date")
        if self.retry_max_wait_seconds < self.retry_initial_wait_seconds:
            raise ValueError("data.retry_max_wait_seconds must be >= retry_initial_wait_seconds")
        return self


class MarketCfg(_Strict):
    timezone: str = "Asia/Kolkata"
    close_time: str = "15:30"
    benchmark: str = "^NSEI"
    benchmarks: list[str] = ["^BSESN", "^CRSLDX"]
    benchmark_probe_ticker: str = "^CRSLDX"
    bse_comparison_index: str = "SENSEX"


class MasterCfg(_Strict):
    group: str = "A"
    statuses: list[Literal["active", "suspended", "delisted"]] = [
        "active",
        "suspended",
        "delisted",
    ]
    segment: str = "Equity"
    nse_equity_list_url: str = "https://archives.nseindia.com/content/equities/EQUITY_L.csv"
    user_agent: str = "Tremor non-commercial research collector/0.1"
    symbol_fallback_min_name_similarity: float = Field(0.85, ge=0, le=1)


class UniverseCfg(_Strict):
    groups: list[str] = ["A", "B"]
    exclude_groups: list[str] = ["T", "Z"]
    require_nse_listing: bool = True
    min_median_turnover: float | None = Field(default=None, ge=0)


class PDFConfig(_Strict):
    archive_first_older_than_days: int = Field(30, ge=0)
    keep_pdfs: bool = False
    keep_sample_n: int = Field(50, ge=0)
    max_pages: int = Field(15, ge=1)
    max_bytes: int = Field(20_000_000, ge=1)
    include_categories: list[str] = Field(default_factory=list)
    exclude_categories: list[str] = Field(default_factory=list)
    tier1a_categories: list[str] = Field(default_factory=list)
    tier1b_categories: list[str] = Field(default_factory=list)
    tier2: Literal["all_other_in_scope"] = "all_other_in_scope"
    cid_ratio_threshold: float = Field(0.05, ge=0, le=1)
    min_alpha_chars: int = Field(100, ge=0)


class IndianAPIProbeTickersCfg(_Strict):
    large_cap: str = "RELIANCE"
    small_cap: str = "KESORAMIND"
    recent_split: str = "INTERARCH"


class PricesCfg(_Strict):
    lookback_days: int = Field(400, ge=0)
    bse_suffix: str = ".BO"
    nse_suffix: str = ".NS"
    overlap_days: int = Field(5, ge=0)
    recent_action_full_refresh_days: int = Field(10, ge=0)
    max_abs_close_return: float = Field(0.25, gt=0)
    indianapi_base_url: str = "https://stock.indianapi.in"
    indianapi_filter: Literal["price"] = "price"
    crosscheck_tolerance_percent: float = Field(1.0, gt=0)
    indianapi_probe_tickers: IndianAPIProbeTickersCfg = IndianAPIProbeTickersCfg()


class ScheduleCfg(_Strict):
    interval_minutes: int = Field(15, ge=1)
    weekdays: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = [
        "mon",
        "tue",
        "wed",
        "thu",
        "fri",
    ]
    window_start: time = time(9, 0)
    window_end: time = time(19, 0)
    catchup_time: time = time(21, 0)

    @model_validator(mode="after")
    def _check_window(self) -> ScheduleCfg:
        if self.window_start >= self.window_end:
            raise ValueError("schedule.window_start must be before window_end")
        if self.catchup_time <= self.window_end:
            raise ValueError("schedule.catchup_time must be after window_end")
        if not self.weekdays:
            raise ValueError("schedule.weekdays must not be empty")
        return self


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


class FundamentalsCfg(_Strict):
    shares_start_date: date = date(2021, 1, 1)
    filing_grace_days: Literal[21] = 21
    stale_share_days: int = Field(180, ge=1)


class BackfillCfg(_Strict):
    eligible_master_companies: int = Field(2328, ge=1)
    weekday_announcement_pages: int = Field(13, ge=1)
    results_weekday_pages: int = Field(26, ge=1)
    results_week_share: float = Field(0.30, ge=0, le=1)
    failure_window: int = Field(300, ge=1)
    failure_min_requests: int = Field(300, ge=1)
    failure_fraction: float = Field(0.05, ge=0, le=1)
    cooldown_seconds: int = Field(600, ge=0)
    max_auto_resumes: int = Field(6, ge=0)
    transport_backoff_seconds: tuple[float, ...] = (30, 60, 120)
    announcement_spacing_multiplier: float = Field(1.25, ge=1)
    announcement_spacing_max_seconds: float = Field(3, gt=0)
    announcement_spacing_reset_successes: int = Field(50, ge=1)
    heartbeat_seconds: int = Field(60, ge=1)
    announcement_page_size: int = Field(50, ge=1)
    repeated_limit_responses: int = Field(3, ge=1)
    status_interval_seconds: int = Field(300, ge=1)
    canary_start_date: date = date(2022, 1, 3)
    canary_end_date: date = date(2022, 1, 14)
    canary_fundamentals_companies: int = Field(20, ge=1)
    canary_price_companies: int = Field(50, ge=1)
    canary_pdfs: int = Field(200, ge=1)
    pdf_terminal_failure_fraction: float = Field(0.02, ge=0, le=1)
    weekend_announcement_pages: int = Field(3, ge=0)
    bse_package_groups: int = Field(24, ge=1)
    tier1a_projected_pdfs: int = Field(61671, ge=0)

    @model_validator(mode="after")
    def _check_window(self) -> BackfillCfg:
        if not self.transport_backoff_seconds or any(
            value < 0 for value in self.transport_backoff_seconds
        ):
            raise ValueError("transport_backoff_seconds must list nonnegative delays")
        if self.failure_min_requests > self.failure_window:
            raise ValueError("failure_min_requests cannot exceed failure_window")
        if self.results_weekday_pages < self.weekday_announcement_pages:
            raise ValueError("results_weekday_pages cannot be below weekday_announcement_pages")
        if self.canary_end_date < self.canary_start_date:
            raise ValueError("canary_end_date cannot be before canary_start_date")
        return self


class TremorConfig(_Strict):
    project: ProjectCfg = ProjectCfg()
    paths: PathsCfg = PathsCfg()
    data: DataCfg
    market: MarketCfg = MarketCfg()
    master: MasterCfg = MasterCfg()
    universe: UniverseCfg = UniverseCfg()
    pdf: PDFConfig = PDFConfig()
    prices: PricesCfg = PricesCfg()
    fundamentals: FundamentalsCfg = FundamentalsCfg()
    backfill: BackfillCfg = BackfillCfg()
    schedule: ScheduleCfg = ScheduleCfg()
    labels: LabelsCfg = LabelsCfg()
    validation: ValidationCfg = ValidationCfg()
    features: FeaturesCfg = FeaturesCfg()
    backtest: BacktestCfg = BacktestCfg()
    logging: LoggingCfg = LoggingCfg()

    @property
    def price_start_date(self) -> date:
        return self.data.start_date - timedelta(days=self.prices.lookback_days)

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
