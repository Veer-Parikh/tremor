"""Phase 0: the foundation every later phase relies on."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pytest
import yaml
from pydantic import ValidationError

from tremor.core.config import load_config
from tremor.core.logging import get_logger, setup_logging
from tremor.core.paths import ensure_dirs, table_path
from tremor.core.seeds import set_global_seed

CONFIG_FILE = Path(__file__).resolve().parents[2] / "config" / "config.yaml"


def test_default_config_loads() -> None:
    cfg = load_config(CONFIG_FILE)
    assert cfg.market.close_time == "15:30"
    assert cfg.market.benchmark == "^NSEI"
    assert cfg.market.benchmarks == ["^BSESN", "^CRSLDX"]
    assert cfg.labels.horizons_days == [1, 5]
    assert cfg.backtest.cost_bps_per_side > 0
    assert cfg.data.batch_size > 0
    assert cfg.universe.groups == ["A", "B"]
    assert cfg.universe.exclude_groups == ["T", "Z"]
    assert cfg.universe.require_nse_listing
    assert cfg.universe.min_median_turnover is None
    assert cfg.pdf.max_pages == 15
    assert not cfg.pdf.keep_pdfs
    assert cfg.pdf.keep_sample_n == 50


def test_unknown_key_is_rejected(tmp_path: Path) -> None:
    raw = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
    raw["data"]["typo_key"] = 1
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(p)


def test_purge_shorter_than_horizon_is_rejected(tmp_path: Path) -> None:
    raw = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
    raw["validation"]["purge_days"] = 1
    p = tmp_path / "c.yaml"
    p.write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ValidationError, match="purge_days"):
        load_config(p)


def test_env_overrides_log_level(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TREMOR_LOG_LEVEL", "DEBUG")
    assert load_config(CONFIG_FILE).logging.level == "DEBUG"


def test_logging_writes_json_with_run_id(tmp_path: Path) -> None:
    log_file = tmp_path / "t.log"
    run_id = setup_logging(level="INFO", log_file=log_file, run_id="test-run")
    get_logger("unit").info("hello", extra={"ctx": {"rows": 3}})
    for h in logging.getLogger("tremor").handlers:
        h.flush()
    record = json.loads(log_file.read_text(encoding="utf-8").strip().splitlines()[-1])
    assert run_id == "test-run"
    assert record["run_id"] == "test-run"
    assert record["msg"] == "hello"
    assert record["rows"] == 3


def test_seed_is_deterministic() -> None:
    a = set_global_seed(7).random(3)
    b = set_global_seed(7).random(3)
    assert np.array_equal(a, b)


def test_paths(cfg) -> None:  # type: ignore[no-untyped-def]
    ensure_dirs(cfg)
    assert Path(cfg.paths.data_raw).is_dir()
    assert Path(cfg.paths.announcement_state).parent.is_dir()
    assert not Path(cfg.paths.announcement_state).is_dir()
    assert table_path(cfg, "processed", "events").name == "events.parquet"
    with pytest.raises(ValueError):
        table_path(cfg, "bogus", "x")  # type: ignore[arg-type]
