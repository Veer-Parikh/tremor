# Repository layout

```text
Tremor/
├── AGENTS.md                  canonical rules for every coding assistant
├── CLAUDE.md                  -> AGENTS.md
├── README.md
├── pyproject.toml             package, extras (ingest/ml/app/dev), ruff, mypy, pytest config
├── Makefile                   local + docker-* targets
├── .pre-commit-config.yaml    ruff, nbstripout, fast tests
├── .env.example               env vars for compose and CLI
├── config/config.yaml         every tunable value
├── src/tremor/
│   ├── core/                  config · logging · paths · seeds · timing
│   ├── ingest/                Layer 1
│   ├── prep/                  Layer 2
│   ├── features/              Layer 3
│   ├── models/                Layer 4
│   ├── validation/            Layer 4
│   ├── explain/               Layer 5
│   ├── backtest/              Layer 5
│   ├── pipeline/              orchestrates data / train / eval
│   └── cli.py                 `tremor` entry point
├── app/                       Layer 6, Streamlit (read-only)
├── notebooks/                 exploration only
├── tests/
│   ├── unit/                  fast, pure tests
│   ├── leakage/               N1 guards (marker: leakage)
│   ├── integration/           CLI / pipeline on fixtures (marker: integration)
│   └── fixtures/              tiny committed datasets
├── infra/
│   ├── docker/                Dockerfile, compose.yaml, entrypoint.sh
│   ├── scripts/               tremor.ps1, bootstrap.sh/.ps1
│   └── ci/                    CI notes (workflow in .github/workflows)
├── docs/                      spec, architecture, requirements, decisions, plans, audits, guides, runbooks
├── memory/                    CURRENT_STATE.md + changelog/YYYY-MM-DD.md
├── data/{raw,interim,processed}/   gitignored
├── artifacts/                 gitignored: models, fold predictions, caches
├── reports/                   results.csv (committed) + figures/ (gitignored)
├── logs/                      gitignored: JSON-lines run logs
├── .github/                   CI workflow, copilot-instructions.md
└── .vscode/                   settings, extensions, launch, tasks
```

Deviation from the spec's layout: added `core/` (foundation), `pipeline/` (orchestration),
`models/base.py` (shared interface) and split `tests/` by kind. Recorded in ADR-0009/0011 and the
2026-11-26 changelog.
