"""Offline backfill coordination and stop-rule acceptance."""

from collections import Counter
from datetime import date
from pathlib import Path
from threading import Barrier, Event
from time import monotonic

import pandas as pd
import pytest
import requests
from typer.testing import CliRunner

from tremor import cli
from tremor.common.io import read_state, write_state
from tremor.core.config import BackfillCfg, TremorConfig
from tremor.ingest.pdfs import PDFCollectionResult
from tremor.pipeline import backfill_stages
from tremor.pipeline.backfill_control import (
    HostBusyError,
    RequestHealth,
    StopBackfill,
    active_health,
    host_lock,
    protect_requests,
)
from tremor.pipeline.backfill_runner import (
    _legacy_progress_hashes,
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
    for _ in range(284):
        health.record(200)
    for _ in range(15):
        health.record(500)
    assert not stop.is_set()
    with pytest.raises(StopBackfill, match=r"failure rate 5\.3%"):
        health.record(None)
    assert not stop.is_set() and health.failed == 16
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
        if stage == 6:
            return StageResult(0)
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


def test_final_retry_and_partial_dq_block_pass(cfg: TremorConfig) -> None:
    calls: Counter[int] = Counter()

    def execute(stage: int, run_cfg: TremorConfig, snapshot: date, canary: bool) -> StageResult:
        calls[stage] += 1
        return StageResult(0, int(stage == 3))

    assert not run_backfill(cfg, None, canary=True, emit=lambda _: None, execute=execute)
    state = read_state(progress_path(cfg, True))["stages"]
    assert calls[3] == 2 and state["3"]["status"] == "failed"
    assert calls[5] == 0 and state["6"]["status"] == "partial"


def test_canary_resume_migrates_progress_and_skips_passed_stages(cfg: TremorConfig) -> None:
    calls: Counter[int] = Counter()
    ready = False

    def execute(stage: int, run_cfg: TremorConfig, snapshot: date, canary: bool) -> StageResult:
        calls[stage] += 1
        return StageResult(stage, int(not ready and stage in {2, 5}))

    def run() -> bool:
        return run_backfill(cfg, None, canary=True, emit=lambda _: None, execute=execute)

    assert not run()
    path = progress_path(cfg, True)
    state = read_state(path)
    state["config_hash"] = next(iter(_legacy_progress_hashes(cfg)))
    write_state(path, state)
    ready = True
    calls.clear()
    assert run()
    assert calls == Counter({2: 1, 5: 1, 6: 1})
    assert all(row["status"] == "done" for row in read_state(path)["stages"].values())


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


@pytest.mark.parametrize(("status", "code", "errors"), [("ok", 200, 0), ("http_error", 503, 1)])
def test_pdf_canary_uses_available_attachments(
    cfg: TremorConfig, monkeypatch: pytest.MonkeyPatch, status: str, code: int, errors: int
) -> None:
    frame = pd.DataFrame(
        {
            "ann_id": ["one", "two"],
            "scrip_code": ["10", "10"],
            "attachment_name": ["one.pdf", ""],
            "dissemination_time_ist": [cfg.backfill.canary_start_date] * 2,
        }
    )
    monkeypatch.setattr(backfill_stages, "_read_announcements", lambda _: frame)
    monkeypatch.setattr(
        backfill_stages, "eligible_master", lambda *_: pd.DataFrame({"scrip_code": ["10"]})
    )
    monkeypatch.setattr(backfill_stages, "pdf_tier", lambda *_: "1a")

    def collect(_cfg, selected, **kwargs):
        assert list(selected["ann_id"]) == ["one"]
        return PDFCollectionResult(
            1,
            pd.DataFrame(
                {
                    "ann_id": ["one"],
                    "status": [status],
                    "http_status": [code],
                    "url_used": ["https://www.bseindia.com/xml-data/corpfiling/AttachHis/one.pdf"],
                }
            ),
            pd.DataFrame({"ann_id": ["one"], "status": [status]}),
        )

    monkeypatch.setattr(backfill_stages, "collect_announcement_pdfs", collect)
    result = backfill_stages.execute_stage(5, cfg, date(2026, 12, 2), True)
    assert result.errors == errors
    assert result.detail and "Available tier 1a attachments: 1" in result.detail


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


def test_trip_pauses_only_stage_three_then_resumes(cfg: TremorConfig) -> None:
    calls: Counter[int] = Counter()
    stage_two_finished = Event()
    tripped = Event()
    policy = cfg.backfill.model_copy(update={"cooldown_seconds": 0})
    cfg = cfg.model_copy(update={"backfill": policy})

    def execute(stage: int, run_cfg: TremorConfig, snapshot: date, canary: bool) -> StageResult:
        calls[stage] += 1
        if stage == 3 and calls[stage] == 1:
            health = active_health.get()
            assert health is not None
            try:
                for _ in range(3):
                    health.record(429)
            finally:
                tripped.set()
        if stage == 2:
            assert tripped.wait(5)
            health = active_health.get()
            assert health is not None
            health.before()
            stage_two_finished.set()
        if stage == 3 and calls[stage] == 2:
            assert stage_two_finished.wait(5)
        return StageResult(0)

    assert run_backfill(cfg, None, canary=True, emit=lambda _: None, execute=execute)
    assert calls[2] == 1 and calls[3] == 2
    result = read_state(progress_path(cfg, True))["stages"]
    assert result["3"]["auto_resumes"] == 1
    assert result["3"]["last_heartbeat"]


def test_transport_retry_counts_only_final_outcome(
    cfg: TremorConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tremor.ingest.bse_client import BSEClient

    outcomes = iter([None, 200, None, None])

    def request(_session, _method, _url, **kwargs):
        status = next(outcomes)
        if status is None:
            raise ConnectionError("mock wire failure")
        response = requests.Response()
        response.status_code = status
        return response

    monkeypatch.setattr(requests.Session, "request", request)
    health = RequestHealth(
        BackfillCfg(transport_backoff_seconds=(0,)), Event(), None, lambda _: None
    )
    token = active_health.set(health)
    try:
        with protect_requests(), requests.Session() as session:
            client = BSEClient(cfg, client_factory=lambda **_: session)
            client.delay_seconds = client.retry_initial_wait_seconds = (
                client.retry_jitter_seconds
            ) = 0
            client.max_retries = 1
            with client:
                assert client._request(lambda api: session.get("https://example.invalid")).ok
                with pytest.raises(ConnectionError):
                    client._request(lambda api: session.get("https://example.invalid"))
    finally:
        active_health.reset(token)
    assert (health.done, health.retried, health.failed) == (1, 1, 1)
    assert list(health.window) == [False, True]


def test_adaptive_announcement_spacing_and_backoff() -> None:
    health = RequestHealth(BackfillCfg(), Event(), None, lambda _: None, 1.5)
    for expected in (30, 60, 120, 120):
        health.observe_attempt(None, announcement=True)
        assert health.backoff == expected
    assert health.delay == 3
    health.observe_attempt(200, announcement=True)
    assert health.backoff == 0
    for _ in range(49):
        health.observe_attempt(200, announcement=True)
    assert health.delay == 1.5


def test_auto_resume_budget_exhaustion_marks_needs_attention(cfg: TremorConfig) -> None:
    policy = cfg.backfill.model_copy(update={"cooldown_seconds": 0, "max_auto_resumes": 2})
    cfg = cfg.model_copy(update={"backfill": policy})
    attempts = 0

    def execute(stage: int, run_cfg: TremorConfig, snapshot: date, canary: bool) -> StageResult:
        nonlocal attempts
        if stage == 3:
            attempts += 1
            health = active_health.get()
            assert health is not None
            for _ in range(3):
                health.record(403)
        return StageResult(0)

    assert not run_backfill(cfg, None, canary=True, emit=lambda _: None, execute=execute)
    saved = read_state(progress_path(cfg, True))["stages"]
    assert attempts == 3
    assert saved["3"]["status"] == "needs_attention"
    assert saved["3"]["auto_resumes"] == 2
    assert saved["5"]["status"] == "pending"
    assert saved["6"]["status"] == "partial"


def test_running_stage_heartbeats_during_local_work(cfg: TremorConfig) -> None:
    policy = cfg.backfill.model_copy(update={"heartbeat_seconds": 1})
    cfg = cfg.model_copy(update={"backfill": policy})

    def execute(stage: int, run_cfg: TremorConfig, snapshot: date, canary: bool) -> StageResult:
        if stage == 1:
            path = progress_path(cfg, True)
            first_beat = read_state(path)["stages"]["1"]["last_heartbeat"]
            expires = monotonic() + 5
            pause = Event()
            while read_state(path)["stages"]["1"]["last_heartbeat"] == first_beat:
                assert monotonic() < expires
                pause.wait(0.05)
        return StageResult(0)

    assert run_backfill(cfg, 1, canary=True, emit=lambda _: None, execute=execute)
