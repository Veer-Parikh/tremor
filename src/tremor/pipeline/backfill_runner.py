"""Run and resume the six Phase 1 backfill stages.

Phase: 1 | Requirements: F1-F4, N2, N3, N7
In: explicit stage selection, validated config, and optional time budget.
Out: atomic progress, stage logs, and isolated canary outputs.
Rule: never start a real run from planning or status.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import ExitStack
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Event
from typing import Any

from tremor.common.io import read_state, write_state
from tremor.core.cancellation import cancel_check
from tremor.core.config import TremorConfig
from tremor.core.http_retry import retry_observer
from tremor.core.logging import get_logger
from tremor.core.paths import ensure_dirs
from tremor.ingest.fundamentals import IST
from tremor.pipeline.backfill_control import (
    HostBusyError,
    RequestHealth,
    StageTrip,
    StopBackfill,
    active_health,
    host_lock,
    observe_retries,
    protect_requests,
)
from tremor.pipeline.backfill_plan import request_budgets
from tremor.pipeline.backfill_stages import StageResult, execute_stage

log = get_logger(__name__)
STAGES = (1, 2, 3, 4, 5, 6)
HOSTS = {
    1: ("bse_api", "nse"),
    2: ("nse",),
    3: ("bse_api",),
    4: ("yahoo",),
    5: ("bse_files",),
    6: (),
}
DEPENDENCIES = {1: (), 2: (1,), 3: (1,), 4: (1,), 5: (1, 3), 6: (1, 2, 3, 4, 5)}
stage_context: ContextVar[int] = ContextVar("backfill_stage", default=0)
StageExecutor = Callable[[int, TremorConfig, date, bool], StageResult]
_RECOVERY_SETTINGS = {
    "cooldown_seconds",
    "max_auto_resumes",
    "transport_backoff_seconds",
    "announcement_spacing_multiplier",
    "announcement_spacing_max_seconds",
    "announcement_spacing_reset_successes",
    "heartbeat_seconds",
    "announcement_page_size",
}
_LEGACY_BREAKER = {"failure_window": 100, "failure_min_requests": 50, "failure_fraction": 0.02}


def _legacy_progress_hashes(cfg: TremorConfig) -> set[str]:
    old = cfg.model_copy(update={"backfill": cfg.backfill.model_copy(update=_LEGACY_BREAKER)})
    return {
        hashlib.sha256(old.model_dump_json(exclude={"backfill": excluded}).encode()).hexdigest()
        for excluded in (_RECOVERY_SETTINGS, _RECOVERY_SETTINGS | {"pdf_terminal_failure_fraction"})
    }


def _heartbeat() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


class StageLogFilter(logging.Filter):
    def __init__(self, stage: int) -> None:
        super().__init__()
        self.stage = stage

    def filter(self, record: logging.LogRecord) -> bool:
        return stage_context.get() == self.stage


def progress_path(cfg: TremorConfig, canary: bool = False) -> Path:
    base = cfg.paths.artifacts / "backfill"
    return (base / "canary" if canary else base) / "progress.json"


def isolated_config(cfg: TremorConfig) -> TremorConfig:
    base = progress_path(cfg, True).parent
    paths = cfg.paths.model_copy(
        update={
            "data_raw": base / "data" / "raw",
            "data_interim": base / "data" / "interim",
            "data_processed": base / "data" / "processed",
            "bse_downloads": base / "downloads",
            "announcement_state": base / "state" / "announcements.json",
            "artifacts": base / "artifacts",
            "reports": base / "reports",
            "logs": base / "logs",
        }
    )
    return cfg.model_copy(update={"paths": paths})


class Progress:
    """Merge stage updates atomically so parallel processes cannot lose entries."""

    def __init__(self, cfg: TremorConfig, canary: bool) -> None:
        self.path = progress_path(cfg, canary)
        self.lock = self.path.with_suffix(".lock")
        self.budgets = request_budgets(cfg, canary=canary)
        self.spacing = cfg.data.request_delay_seconds
        signature = hashlib.sha256(
            cfg.model_dump_json(
                exclude={
                    "backfill": (_RECOVERY_SETTINGS - {"announcement_page_size"})
                    | set(_LEGACY_BREAKER)
                    | {"repeated_limit_responses"}
                }
            ).encode()
        ).hexdigest()
        with host_lock(self.lock, wait=True):
            state = read_state(self.path)
            if state and state.get("config_hash") in _legacy_progress_hashes(cfg):
                state["config_hash"] = signature
                for row in state["stages"].values():
                    row["legacy_failed"] = row["failed"]
                    row["failed"] = 0
                write_state(self.path, state)
            if state and state.get("config_hash") != signature:
                raise ValueError(
                    f"Config differs from existing progress at {self.path}; use the original config to resume"
                )
            if not state:
                state = {
                    "config_hash": signature,
                    "canary": canary,
                    "snapshot": datetime.now(IST).date().isoformat(),
                    "stages": {
                        str(stage): {
                            "status": "pending",
                            "done": 0,
                            "failed": 0,
                            "retried": 0,
                            "auto_resumes": 0,
                            "last_heartbeat": None,
                            "pending": self.budgets[stage],
                            "data_errors": 0,
                            "rows": 0,
                            "rate_limit_hits": 0,
                            "elapsed_seconds": 0,
                            "eta_seconds": self.budgets[stage] * self.spacing,
                            "last_error": None,
                        }
                        for stage in STAGES
                    },
                }
                write_state(self.path, state)
            self.snapshot = date.fromisoformat(state["snapshot"])

    def get(self, stage: int) -> dict[str, Any]:
        with host_lock(self.lock, wait=True):
            return dict(read_state(self.path)["stages"][str(stage)])

    def set(self, stage: int, **fields: Any) -> None:
        with host_lock(self.lock, wait=True):
            state = read_state(self.path)
            state["stages"][str(stage)].update(fields, last_heartbeat=_heartbeat())
            write_state(self.path, state)

    def heartbeat(self, stages: list[int]) -> None:
        with host_lock(self.lock, wait=True):
            state = read_state(self.path)
            for stage in stages:
                row = state["stages"][str(stage)]
                if row["status"] in {"running", "cooldown"}:
                    row["last_heartbeat"] = _heartbeat()
            write_state(self.path, state)


def _status_line(stage: str, row: dict[str, Any], base_spacing: float) -> str:
    resume = f", resumes at {row['resume_at']}" if row.get("resume_at") else ""
    legacy = row.get("legacy_failed", row["failed"] if "retried" not in row else 0)
    attempts = f", legacy failed attempts={legacy:,}" if legacy else ""
    return (
        f"Stage {stage}: {row['status']}, rows={row['rows']:,}, done={row['done']:,}, "
        f"pending~{row['pending']:,}, retried={row.get('retried', 0):,}, "
        f"final failures={row['failed'] if 'legacy_failed' in row or 'retried' in row else '-'}, "
        f"auto-resumes={row.get('auto_resumes', 0)}, "
        f"spacing={row.get('request_spacing_seconds', base_spacing if stage != '6' else 0):.3g}s, "
        f"data errors={row['data_errors']:,}, 403/429={row['rate_limit_hits']:,}, "
        f"elapsed={row['elapsed_seconds']:.1f}s, ETA~{row['eta_seconds']:.0f}s, "
        f"heartbeat={row.get('last_heartbeat') or '-'}{resume}{attempts}, "
        f"last error={row['last_error'] or '-'}"
    )


def render_backfill_status(cfg: TremorConfig, canary: bool = False) -> str:
    path = progress_path(cfg, canary)
    state = read_state(path)
    policy = cfg.backfill
    rule = (
        f"Stop rule: >{policy.failure_fraction:.0%} of the last {policy.failure_window} final requests "
        f"(minimum {policy.failure_min_requests}), or {policy.repeated_limit_responses} consecutive "
        f"HTTP 403/429 responses. Stage cooldown {policy.cooldown_seconds}s; "
        f"up to {policy.max_auto_resumes} auto-resumes per run. "
        f"Heartbeat every {policy.heartbeat_seconds}s."
    )
    if not state:
        return f"{rule}\nNo saved {'canary' if canary else 'historical'} progress at {path}."
    return "\n".join(
        [
            rule,
            *(
                _status_line(stage, row, cfg.data.request_delay_seconds)
                for stage, row in state["stages"].items()
            ),
        ]
    )


def render_canary_table(cfg: TremorConfig) -> str:
    state = read_state(progress_path(cfg, True))
    estimates = request_budgets(cfg, canary=True)
    lines = [
        "Stage | Result | Rows written | Errors (HTTP + data) | 403/429 | Elapsed / projected",
        "--- | --- | ---: | ---: | ---: | ---:",
    ]
    for stage in STAGES:
        row = state["stages"][str(stage)]
        projected = estimates[stage] * cfg.data.request_delay_seconds
        result = "PASS" if row["status"] == "done" else f"FAIL ({row['status']})"
        errors = row["failed"] + row["data_errors"]
        lines.append(
            f"{stage} | {result} | {row['rows']:,} | {errors:,} | {row['rate_limit_hits']:,} | {row['elapsed_seconds']:.1f}s / {projected:.1f}s"
        )
    for stage in (2, 5):
        detail = state["stages"][str(stage)].get("detail") or state["stages"][str(stage)].get(
            "last_error"
        )
        if detail:
            lines.extend(["", f"Stage {stage} details", str(detail)])
    return "\n".join(lines)


def _stage_job(
    stage: int,
    cfg: TremorConfig,
    progress: Progress,
    lock_root: Path,
    canary: bool,
    stop: Event,
    deadline: float | None,
    execute: StageExecutor,
    *,
    partial: bool = False,
) -> bool:
    started = time.monotonic()
    with ExitStack() as stack:
        try:
            for host in ("stage" + str(stage), *HOSTS[stage]):
                stack.enter_context(host_lock(lock_root / f"{host}.lock"))
        except HostBusyError as exc:
            log.warning("%s", exc)
            return False
        prior = progress.get(stage)
        if prior["status"] == "done":
            return True
        spacing = progress.spacing if HOSTS.get(stage) else 0
        progress.set(
            stage,
            status="running",
            data_errors=0,
            auto_resumes=0,
            request_spacing_seconds=spacing,
            resume_at=None,
        )
        resumes = 0
        cooldown_elapsed = 0.0
        stage_token = stage_context.set(stage)
        path = cfg.paths.logs / f"backfill_stage{stage}.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(path, encoding="utf-8")
        handler.addFilter(StageLogFilter(stage))
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger = logging.getLogger("tremor")
        logger.addHandler(handler)

        def update(health: RequestHealth, **extra: Any) -> None:
            elapsed = time.monotonic() - started
            done = prior["done"] + health.done
            failed = prior["failed"] + health.failed
            remaining = max(0, progress.budgets[stage] - done)
            pace = (
                (elapsed - cooldown_elapsed) / (health.done + health.failed)
                if health.done + health.failed
                else progress.spacing
            )
            fields = {
                "done": done,
                "failed": failed,
                "retried": prior.get("retried", 0) + health.retried,
                "auto_resumes": resumes,
                "request_spacing_seconds": health.delay,
                "pending": remaining,
                "rate_limit_hits": prior["rate_limit_hits"] + health.rate_limits,
                "elapsed_seconds": round(prior["elapsed_seconds"] + elapsed, 2),
                "eta_seconds": remaining * pace,
                "last_error": health.last_error or prior.get("last_error"),
            }
            fields.update(extra)
            progress.set(stage, **fields)

        health = RequestHealth(cfg.backfill, stop, deadline, update, spacing)
        token = active_health.set(health)
        cancel_token = cancel_check.set(health.before)
        retry_token = retry_observer.set(observe_retries)
        try:
            health.before()
            log.info("Stage %s started (canary=%s; snapshot=%s)", stage, canary, progress.snapshot)
            while True:
                try:
                    try:
                        result = execute(stage, cfg, progress.snapshot, canary)
                    except Exception as exc:
                        if stage == 6:
                            raise
                        result = StageResult(0, 1, f"{type(exc).__name__}: {exc}")
                    if result.errors and stage != 6:
                        log.warning("Final retry pass for stage %s: %s", stage, result.detail)
                        health.before()
                        retried = execute(stage, cfg, progress.snapshot, canary)
                        result = StageResult(
                            result.rows + retried.rows if stage == 3 else retried.rows,
                            retried.errors,
                            retried.detail,
                        )
                    break
                except StageTrip as exc:
                    policy = cfg.backfill
                    if resumes >= policy.max_auto_resumes:
                        message = (
                            f"{exc}; exhausted {resumes} auto-resumes. Inspect stage {stage} logs."
                        )
                        update(health, status="needs_attention", last_error=message, resume_at=None)
                        log.error("%s", message)
                        return False
                    pause = policy.cooldown_seconds
                    resume_at = (datetime.now(IST) + timedelta(seconds=pause)).isoformat(
                        timespec="seconds"
                    )
                    update(
                        health,
                        status="cooldown",
                        resume_at=resume_at,
                        eta_seconds=progress.get(stage)["eta_seconds"] + pause,
                    )
                    log.warning("Stage %s cooling down for %ss: %s", stage, pause, exc)
                    began = time.monotonic()
                    health.wait(pause, cooling_down=True)
                    cooldown_elapsed += time.monotonic() - began
                    resumes += 1
                    health.reset_breaker()
                    update(health, status="running", resume_at=None)
                    log.info(
                        "Stage %s auto-resumed (%s/%s)", stage, resumes, policy.max_auto_resumes
                    )
            health.before()
            if result.errors:
                update(
                    health,
                    status="failed",
                    rows=result.rows,
                    data_errors=result.errors,
                    last_error=result.detail or "Collector reported incomplete work",
                )
                log.error("Stage %s incomplete: %s", stage, result.detail)
                return False
            update(
                health,
                status="partial" if partial else "done",
                rows=result.rows,
                pending=0,
                eta_seconds=0,
                last_error="Partial DQ: preceding stages did not all pass"
                if partial
                else health.last_error,
                detail=result.detail,
            )
            if partial:
                log.warning("PARTIAL DQ: preceding stages did not all pass")
            log.info("Stage %s finished: %s rows; %s", stage, result.rows, result.detail)
            return True
        except KeyboardInterrupt as exc:
            if not isinstance(exc, StopBackfill):
                stop.set()
            update(health, status="stopped", last_error=str(exc) or "Interrupted", resume_at=None)
            log.warning("Stage %s stopped: %s", stage, exc)
            return False
        except Exception as exc:
            update(
                health, status="failed", data_errors=1, last_error=f"{type(exc).__name__}: {exc}"
            )
            log.exception("Stage %s failed", stage)
            return False
        finally:
            retry_observer.reset(retry_token)
            cancel_check.reset(cancel_token)
            active_health.reset(token)
            logger.removeHandler(handler)
            handler.close()
            stage_context.reset(stage_token)


def run_backfill(
    cfg: TremorConfig,
    stage: int | None,
    *,
    canary: bool = False,
    deadline: float | None = None,
    emit: Callable[[str], None],
    execute: StageExecutor = execute_stage,
) -> bool:
    if cfg.data.price_source != "yfinance" or cfg.data.exchanges != ["BSE"]:
        raise ValueError("Backfill host schedule requires BSE announcements and Yahoo prices")
    progress = Progress(cfg, canary)
    run_cfg = isolated_config(cfg) if canary else cfg
    ensure_dirs(run_cfg)
    lock_root = cfg.paths.artifacts / "backfill" / "locks"
    target = set(STAGES if stage is None else [stage])
    completed = {item for item in STAGES if progress.get(item)["status"] == "done"}
    if stage is not None and stage != 6 and not set(DEPENDENCIES[stage]).issubset(completed):
        dependencies = ", ".join(str(item) for item in DEPENDENCIES[stage] if item not in completed)
        raise ValueError(f"Stage {stage} requires completed stage(s): {dependencies}")
    stop = Event()
    pending = target - completed
    active: dict[Future[bool], int] = {}
    interval = cfg.backfill.status_interval_seconds
    next_report = time.monotonic() + interval
    heartbeat_interval = cfg.backfill.heartbeat_seconds
    next_heartbeat = time.monotonic() + heartbeat_interval
    with protect_requests(), ThreadPoolExecutor(max_workers=3) as pool:
        try:
            while pending or active:
                if not stop.is_set():
                    ready = sorted(item for item in pending if set(DEPENDENCIES[item]) <= completed)
                    for item in ready:
                        future = pool.submit(
                            _stage_job,
                            item,
                            run_cfg,
                            progress,
                            lock_root,
                            canary,
                            stop,
                            deadline,
                            execute,
                        )
                        active[future] = item
                        pending.remove(item)
                if not active:
                    break
                now = time.monotonic()
                if deadline is not None and now >= deadline:
                    stop.set()
                timeout = max(0.05, min(next_report, next_heartbeat) - now)
                if deadline is not None and not stop.is_set():
                    timeout = min(timeout, max(0.05, deadline - now))
                ready_futures, _ = wait(active, timeout=timeout, return_when=FIRST_COMPLETED)
                for future in ready_futures:
                    item = active.pop(future)
                    if future.result():
                        completed.add(item)
                    emit(_status_line(str(item), progress.get(item), progress.spacing))
                if time.monotonic() >= next_heartbeat and active:
                    progress.heartbeat(list(active.values()))
                    next_heartbeat = time.monotonic() + heartbeat_interval
                if time.monotonic() >= next_report:
                    for item in STAGES:
                        emit(_status_line(str(item), progress.get(item), progress.spacing))
                    next_report = time.monotonic() + interval
        except KeyboardInterrupt:
            stop.set()
            emit("Interrupted. Waiting for in-flight requests to save state.")
    if 6 not in completed and (canary or stage in (None, 6)):
        dq_stop = Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            dq = pool.submit(
                _stage_job,
                6,
                run_cfg,
                progress,
                lock_root,
                canary,
                dq_stop,
                None,
                execute,
                partial=True,
            )
            try:
                while not wait([dq], timeout=heartbeat_interval).done:
                    progress.heartbeat([6])
                dq.result()
            except KeyboardInterrupt:
                dq_stop.set()
                emit("Interrupted partial DQ.")
        emit(_status_line("6", progress.get(6), progress.spacing))
    return target <= completed
