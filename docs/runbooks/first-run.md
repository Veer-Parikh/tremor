# Runbook: first run from a fresh clone

## Preconditions

- Docker Desktop running **or** Python 3.11 installed.
- Repo cloned; you are at the repo root.

## Steps (Docker)

1. `Copy-Item .env.example .env` (bash: `cp .env.example .env`)
2. `.\infra\scripts\tremor.ps1 docker-build`
3. `.\infra\scripts\tremor.ps1 docker-test` → expect all green, some tests reported as *skipped* (future phases).
4. `.\infra\scripts\tremor.ps1 docker-data`, `docker-train`, `docker-eval`.

## Steps (local)

1. `.\infra\scripts\bootstrap.ps1` (creates `.venv`, installs extras, runs fast tests).
2. `.\.venv\Scripts\Activate.ps1`
3. `tremor info` → prints the resolved config.
4. `tremor data`, `tremor train`, `tremor eval`.

## Verification

- `logs/tremor.log` contains JSON lines with a `run_id` for each command.
- Until Phases 1–6 land, each command logs `... not implemented yet ...` at WARNING and exits 0.

## Rollback

Nothing to roll back: generated folders (`data/`, `artifacts/`, `logs/`) can be deleted, except
`data/raw/` once real data exists — never delete that without a backup.
