# Docker guide

Files: `infra/docker/Dockerfile`, `infra/docker/compose.yaml`. Overview: `infra/README.md`. Decision: ADR-0008.

## First run

```powershell
Copy-Item .env.example .env
.\infra\scripts\tremor.ps1 docker-build
.\infra\scripts\tremor.ps1 docker-test     # ruff + mypy + pytest inside the dev image
.\infra\scripts\tremor.ps1 docker-data     # tremor data
.\infra\scripts\tremor.ps1 docker-app      # http://localhost:8501
```

(`make docker-*` is identical where `make` exists.)

## Image stages

| Stage | Built from | Contains | Used by |
| --- | --- | --- | --- |
| `base` | `python:3.11-slim` | system libs, non-root user, dependency metadata | all |
| `runtime` | base | core + `ingest` + `ml` extras, `src/`, `config/` | `pipeline` service |
| `app` | base | core + `app` + `ml` extras, `app/` | `app` service |
| `dev` | runtime | + `dev` extras, `make`, `git` | `dev` service, CI |

## Rules

- Never `COPY data/` into an image; data is mounted from the host (`.dockerignore` excludes it).
- Outputs written by containers land in the host's `data/`, `artifacts/`, `reports/`, `logs/`.
- The `app` service mounts `artifacts/` and `reports/` **read-only**.
- Heavy model weights (sentence-transformers) are cached in the `hf-cache` named volume.
- Rebuild after changing `pyproject.toml`: `docker-build`.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `permission denied` writing to a mount on Linux | host dirs must be writable by uid 1000, or run with `--user $(id -u)` |
| Changes in `src/` not visible in `pipeline` | `pipeline` uses a built image: rebuild, or use `dev` (live mount) |
| Port 8501 busy | set `STREAMLIT_PORT` in `.env` |
