# Development guide

## Setup

```powershell
# Windows, local venv (Python 3.11 required — 3.12 is not the target, ADR-0009)
.\infra\scripts\bootstrap.ps1
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux / WSL
./infra/scripts/bootstrap.sh && source .venv/bin/activate
```

Or skip local Python entirely: `make docker-build && make docker-shell` (or `tremor.ps1 docker-shell`).

## Daily loop

1. Read `memory/CURRENT_STATE.md` and the active phase plan.
2. Pick the next unticked task. Un-skip (or write) its test; run it; watch it fail.
3. Implement in the module named by the plan. Keep the module docstring contract accurate.
4. `make test-fast` while iterating; `make check` before you stop.
5. Tick the task, add a changelog entry, update CURRENT_STATE if status changed.

## Adding things

| Adding | Steps |
| --- | --- |
| A config value | Add to `config/config.yaml` **and** the pydantic model in `core/config.py` (extra keys are rejected). Add a test if it has constraints. |
| A dependency | Add to the right extra in `pyproject.toml` (`ingest`, `ml`, `app`, `dev`); rebuild Docker; changelog. |
| A pipeline stage | Pure function in its layer module + call from `pipeline/<cmd>.py` inside `log_stage(...)`. |
| A model | Implement `ProbabilisticClassifier`; register in `pipeline/train.py`; it automatically gets the same folds. |
| A table | Document the schema in `docs/architecture/data-contracts.md`; add a schema test. |
| A Make target | Add the twin in `infra/scripts/tremor.ps1` (ADR-0008). |

## Git conventions (once `git init` is done)

- Branch per phase task: `phase-1/announcement-collector`.
- Conventional commit prefixes: `feat:`, `fix:`, `test:`, `docs:`, `refactor:`, `chore:`, `infra:`.
- Pre-commit must pass; never `--no-verify`.
- Never commit anything under `data/`, `artifacts/`, `logs/`, or `.env`.
