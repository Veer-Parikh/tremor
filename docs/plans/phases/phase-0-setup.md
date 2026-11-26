# Phase 0: Setup

| Field | Value |
| --- | --- |
| Status | In progress |
| Effort | half a day |
| Requirements | F14, N2, N6 |
| Depends on | — |
| Source | `docs/spec/tremor-spec.md` §Phase 0 |

## Goal

A clean, reproducible skeleton: package, config, logging, tests, Docker, docs and memory.

## Build (task list — tick as you go)

- [x] Repo, `pyproject.toml`, folder skeleton
- [ ] Python 3.11 `.venv` via `infra/scripts/bootstrap.ps1`
- [x] `config/config.yaml` + validated loader
- [x] Logging foundation (`tremor.core.logging`, run ids, JSON file log)
- [x] Makefile + `tremor.ps1` + Docker targets
- [x] pre-commit (ruff, nbstripout, fast tests)
- [x] Docs tree, ADRs, phase plans, memory system
- [ ] `git init`, first commit, `pre-commit install`
- [ ] Build Docker images and run `make docker-test`

## Files to create / touch

- `pyproject.toml`
- `Makefile`
- `config/config.yaml`
- `src/tremor/core/*`
- `src/tremor/cli.py`
- `infra/**`
- `docs/**`
- `memory/**`

## Tests (write first, watch fail, then implement)

- [x] `pytest` and `ruff` pass on the skeleton
- [x] `tests/unit/test_core.py`: config validation, env overrides, JSON logging with run id, seeding
- [x] `tests/integration/test_cli_smoke.py`: `tremor data|train|eval|info` exit 0

## Exit criteria (done when)

`make data`, `make train` and `make eval` exist and run (as logged no-ops); `make check` is green locally and in Docker.

Also required: `make check` green; changelog entry; `memory/CURRENT_STATE.md` updated.

## Risks and mitigations

- `make` missing on Windows → use `infra/scripts/tremor.ps1` or Docker.

## Notes / handoff log

_Append dated notes here while the phase is active (decisions in progress, gotchas, partial results)._

- 2026-11-26: Skeleton verified locally (ruff, mypy, pytest green on Python 3.12). `.venv` on 3.11, git init and Docker build still open: see memory/CURRENT_STATE.md.
