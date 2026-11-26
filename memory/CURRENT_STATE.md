# Current state

_Last updated: 2026-11-26 16:30 IST by Claude Opus 5.5_

## Phase

**Phase 0 — Setup: nearly done.** Plan: [`docs/plans/phases/phase-0-setup.md`](../docs/plans/phases/phase-0-setup.md)

## Done

- Full repo skeleton matching the six-layer architecture (`src/tremor/{core,ingest,prep,features,models,validation,explain,backtest,pipeline}`).
- Foundation implemented and tested: validated config (`core/config.py`), structured logging with run ids (`core/logging.py`, `core/timing.py`), paths, seeding.
- CLI `tremor data | train | eval | info` runs end to end as logged no-ops.
- Implemented early because tests need them: `MajorityClass`, `brier_score`, `apply_round_trip_cost`.
- Tests: 17 passing, 18 phase placeholders skipped (they encode each phase's acceptance checks).
- ruff clean, mypy strict clean (verified locally on Python 3.12 in a throwaway venv).
- Docker: multi-stage Dockerfile + compose (`pipeline`, `app`, `dev`), Makefile + `tremor.ps1` twins, CI workflow.
- Docs: agent rules (`AGENTS.md`), architecture, data contracts, requirements traceability, 12 ADRs, open decisions, roadmap + 9 phase plans, guides, audits, runbooks.

## Next steps (in order)

1. Start Docker Desktop, then `.\infra\scripts\tremor.ps1 docker-build` and `docker-test` — **images have not been built yet** (daemon was not running).
2. Install Python 3.11 and run `.\infra\scripts\bootstrap.ps1` (project targets 3.11; machine currently has 3.12).
3. `git init`, first commit, `pre-commit install`.
4. Settle open decisions D1, D2, D5, D6 ([`docs/decisions/open-decisions.md`](../docs/decisions/open-decisions.md)) → ADRs.
5. Begin Phase 1: un-skip `tests/unit/test_data.py::test_announcement_schema_and_unique_ids`, implement `ingest/announcements.py` on one month of BSE data.

## Blockers

- None in code. Docker image build and Python 3.11 venv pending on the host (see steps 1–2).

## Open decisions

D1 date range · D2 universe · D4 threshold (Phase 2) · D6 price source. D3, D5 proposed via ADR-0003/0007.

## Key numbers

None yet. First numbers arrive with the Phase 2 majority baseline.
