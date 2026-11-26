# infra/

Everything about *how Tremor runs*, kept separate from *what Tremor computes* (`src/`).

```text
infra/
  docker/
    Dockerfile       multi-stage: base -> runtime (pipeline) | app (Streamlit) | dev (tests/tools)
    compose.yaml     services: pipeline, app, dev; bind-mounts data/ artifacts/ reports/ logs/
    entrypoint.sh    pipeline entrypoint, forwards args to the `tremor` CLI
  scripts/
    tremor.ps1       Windows twin of the Makefile (same target names)
    bootstrap.sh     local venv setup (bash)
    bootstrap.ps1    local venv setup (PowerShell)
  ci/
    README.md        what CI runs; the workflow itself lives in .github/workflows/ci.yml
```

## Services

| Service | Image target | Purpose | Mounts |
| --- | --- | --- | --- |
| `pipeline` | `runtime` | `tremor data / train / eval` | config (ro), data, artifacts, reports, logs |
| `app` | `app` | Streamlit on `:8501` | artifacts + reports **read-only** (dashboard contract) |
| `dev` | `dev` | lint, typecheck, tests, shell | whole repo (live source) |

`pipeline` and `dev` sit behind compose profiles, so `docker compose up` starts only the app.

## Common commands

```bash
make docker-build     # or: .\infra\scripts\tremor.ps1 docker-build
make docker-data
make docker-train
make docker-eval
make docker-app       # http://localhost:8501
make docker-test      # ruff + mypy + pytest inside dev image
make docker-shell
```

## Rules

- Images never bake in data. Data lives on the host and is mounted (N7: no redistribution).
- Containers log JSON to stdout (`TREMOR_LOG_FORMAT=json`); the file log in `logs/` is JSON too.
- Containers run as non-root user `tremor` (uid 1000).
- Python version is pinned to 3.11 via the `PYTHON_VERSION` build arg (ADR-0009).
- Any change here gets an entry in `memory/changelog/` and, if architectural, an ADR.
