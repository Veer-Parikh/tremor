"""Offline backfill coordination and stop-rule acceptance."""

from collections import Counter
from datetime import date
from pathlib import Path
from threading import Barrier, Event

import pandas as pd
import pytest
import requests
from typer.testing import CliRunner

from tremor import cli
from tremor.common.io import read_state
from tremor.core.config import BackfillCfg, TremorConfig
from tremor.pipeline.backfill_control import (
    HostBusyError,
    RequestHealth,
    StopBackfill,
    active_health,
    host_lock,
    protect_requests,
)
from tremor.pipeline.backfill_runner import (
    isolated_config,
    progress_path,
    render_backfill_status,
    run_backfill,
)
from tremor.pipeline.backfill_stages import StageResult, eligible_master


def test_host_locks_conflict_only_on_same_host(tmp_path: Path) -> None:
    bse = tmp_path / "bse_api.lock"
    with (
        host_lock(bse),
        host_lock(tmp_path / "nse.lock"),
        pytest.raises(HostBusyError),
        host_lock(bse),
    ):
        pytest.fail("Second owner acquired the BSE lock")
    with host_lock(bse):
        assert bse.exists()


def test_rolling_failure_stop_and_repeated_limits() -> None:
    stop = Event()
    health = RequestHealth(BackfillCfg(), stop, None, lambda _: None)
    for _ in range(48):
        health.record(200)
    health.record(500)
    assert not stop.is_set()
    with pytest.raises(StopBackfill, match=r"failure rate 4\.0%"):
        health.record(None)
    assert stop.is_set() and health.failed == 2
    consecutive = RequestHealth(BackfillCfg(), Event(), None, lambda _: None)
    consecutive.record(403)
    consecutive.record(429)
    with pytest.raises(StopBackfill, match="consecutive HTTP"):
        consecutive.record(429)


def test_stage_resume_preserves_checkpoint_and_canary_isolation(cfg: TremorConfig) -> None:
    calls: Counter[int] = Counter()

    def execute(stage: int, run_cfg: TremorConfig, snapshot: date, canary: bool) -> StageResult:
        assert canary
        assert run_cfg.paths == isolated_config(cfg).paths
        calls[stage] += 1
        marker = run_cfg.paths.artifacts / "collector.marker"
        if calls[stage] == 1:
            marker.write_text(snapshot.isoformat(), encoding="utf-8")
            raise KeyboardInterrupt
        assert marker.read_text(encoding="utf-8") == snapshot.isoformat()
        return StageResult(12)

    assert not run_backfill(cfg, 1, canary=True, emit=lambda _: None, execute=execute)
    assert "stopped" in render_backfill_status(cfg, True)
    assert run_backfill(cfg, 1, canary=True, emit=lambda _: None, execute=execute)
    assert run_backfill(cfg, 1, canary=True, emit=lambda _: None, execute=execute)
    assert calls[1] == 2
    assert read_state(progress_path(cfg, True))["stages"]["1"]["rows"] == 12
    assert not progress_path(cfg).exists()


def test_all_stages_parallel_and_pdf_waits_only_for_announcements(cfg: TremorConfig) -> None:
    simultaneous = Barrier(3, timeout=10)
    pdf_started = Event()
    announcements_completed = Event()
    finished: set[int] = set()

    def execute(stage: int, run_cfg: TremorConfig, snapshot: date, canary: bool) -> StageResult:
        if stage in {2, 3, 4}:
            assert 1 in finished
            simultaneous.wait()
        if stage == 3:
            announcements_completed.set()
        if stage in {2, 4}:
            assert pdf_started.wait(timeout=10)
        if stage == 5:
            assert announcements_completed.is_set()
            assert not {2, 4}.intersection(finished)
            pdf_started.set()
        if stage == 6:
            assert finished == {1, 2, 3, 4, 5}
        finished.add(stage)
        return StageResult(stage)

    assert run_backfill(cfg, None, canary=True, emit=lambda _: None, execute=execute)
    assert finished == {1, 2, 3, 4, 5, 6}


def test_status_does_not_create_progress(cfg: TremorConfig) -> None:
    path = progress_path(cfg)
    assert "No saved historical progress" in render_backfill_status(cfg)
    assert not path.parent.exists()


def test_eligibility_uses_entire_master_and_freezes_identity(cfg: TremorConfig) -> None:
    day = date(2026, 12, 2)
    folder = cfg.paths.data_interim / "master"
    folder.mkdir(parents=True)
    pd.DataFrame(
        {
            "scrip_code": ["1", "2", "3", "4", "5"],
            "group": ["A", "B", "T", "B", "A"],
            "status": ["active", "ACTIVE", "active", "suspended", "active"],
            "snapshot_date": [day] * 5,
        }
    ).to_parquet(folder / "securities.parquet", index=False)
    mapping = pd.DataFrame(
        {
            "scrip_code": ["1", "2", "3", "4", "5"],
            "nse_symbol": ["ONE", "TWO", "THREE", "FOUR", "FIVE"],
            "mapping_method": ["isin_nse"] * 4 + ["symbol_fallback"],
            "validated": [True] * 5,
        }
    )
    map_path = folder / "ticker_map.parquet"
    mapping.to_parquet(map_path, index=False)
    initial = eligible_master(cfg, day, rebuild=True)
    assert initial["scrip_code"].tolist() == ["1", "2"]
    mapping.assign(mapping_method="none").to_parquet(map_path, index=False)
    pd.testing.assert_frame_equal(initial, eligible_master(cfg, day))


def test_403_429_transport_stops_before_a_fourth_request(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    class Reply:
        status_code = 429

        def close(self) -> None:
            pass

    def request(_session, method, url, **kwargs):
        calls.append(url)
        return Reply()

    monkeypatch.setattr(requests.Session, "request", request)
    health = RequestHealth(BackfillCfg(), Event(), None, lambda _: None)
    token = active_health.set(health)
    try:
        with protect_requests(), requests.Session() as session:
            for _ in range(2):
                session.get("https://example.invalid")
            with pytest.raises(StopBackfill):
                session.get("https://example.invalid")
            with pytest.raises(StopBackfill):
                session.get("https://example.invalid")
    finally:
        active_health.reset(token)
    assert len(calls) == health.rate_limits == 3


@pytest.mark.parametrize("passed", [False, True])
def test_canary_first_only_releases_historical_run_after_pass(
    cfg: TremorConfig, monkeypatch: pytest.MonkeyPatch, passed: bool
) -> None:
    modes = []

    def run(_cfg, stage, *, canary=False, **kwargs):
        modes.append((stage, canary))
        return passed if canary else True

    monkeypatch.setattr(cli, "load_config", lambda _: cfg)
    monkeypatch.setattr(cli, "run_backfill", run)
    monkeypatch.setattr(cli, "render_canary_table", lambda _: "canary results")
    result = CliRunner().invoke(cli.app, ["backfill", "run", "--stage", "all", "--canary-first"])
    assert "canary results" in result.output
    assert modes == ([(None, True), (None, False)] if passed else [(None, True)])
    assert result.exit_code == int(not passed)
