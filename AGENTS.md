# AGENTS.md — Tremor

This is the **single source of truth for any coding assistant** (Claude Code, Codex, Copilot,
Cursor, or a human). `CLAUDE.md` and `.github/copilot-instructions.md` only point here.
If an instruction elsewhere conflicts with this file, this file wins; fix the other file.

## 1. What Tremor is (30 seconds)

Tremor reads **one BSE/NSE corporate announcement** and outputs a **calibrated probability**
that the stock makes an **abnormal move** (|stock return − Nifty 500 return| > threshold)
within **1 and 5 trading days**. The model is the easy part; **data alignment and honest
evaluation** are what the project is judged on.

Full spec: [`docs/spec/tremor-spec.md`](docs/spec/tremor-spec.md). Do not edit the spec to
match code; if reality diverges, write an ADR and update the derived docs.

## 2. Start-of-session protocol (do this every time)

1. Read [`memory/CURRENT_STATE.md`](memory/CURRENT_STATE.md) — current phase, what's done, what's next, blockers.
2. Read the latest file in [`memory/changelog/`](memory/changelog/) — what changed most recently.
3. Read the active phase plan in [`docs/plans/phases/`](docs/plans/phases/).
4. Skim [`docs/decisions/README.md`](docs/decisions/README.md) — the ADR index. Never contradict an `Accepted` ADR silently.
5. Only then open code.

## 3. End-of-session protocol (mandatory, even for small changes)

1. Append an entry to `memory/changelog/YYYY-MM-DD.md` (create the file for today if absent;
   format in [`memory/README.md`](memory/README.md)). Include time (IST), agent name, what changed, why, files touched.
2. Update `memory/CURRENT_STATE.md` if the phase status, next steps or blockers changed.
3. Tick finished tasks in the active phase plan.
4. If you made an architectural or methodological choice → new ADR in `docs/decisions/`.
5. If you reviewed/verified something systematically → a report in `docs/audits/`.

## 4. Non-negotiable rules

| # | Rule | Why |
| --- | --- | --- |
| R1 | **No look-ahead.** A feature may only use data dated strictly before `t0`. Only labels look forward. | N1 — leakage silently inflates every number |
| R2 | Announcements strictly after **15:30 IST** (or on non-trading days) map to the **next trading day**. | ADR-0004 |
| R3 | Validation is **expanding-window walk-forward with purge + embargo**. Never random splits (except the one deliberate comparison). Tuning happens **inside training folds only**. | ADR-0006 |
| R4 | `data/raw/` is **never edited**. Every transform writes to `interim/` or `processed/`. | N2 |
| R5 | Every run is **config-driven** (`config/config.yaml`) and **seeded**. No magic numbers in code. | N2 |
| R6 | Collectors are **idempotent, cached, resumable, polite** (delay + retries + identifiable UA). | N3, N7 |
| R7 | Every number in the README comes from a **generated file** (`reports/results.csv`), never typed by hand. | N8 |
| R8 | The dashboard **reads saved artifacts only**: no network, no training. | Component contract |
| R9 | Backtests **always** include costs and a fixed holding period. | Component contract |
| R10 | All models implement `tremor.models.base.ProbabilisticClassifier` (`fit` / `predict_proba`). | Same folds, same metrics for all |
| R11 | Raw data is never committed or redistributed. | N7 |

## 5. Architecture map (code ↔ layers)

```text
config/config.yaml                 single config, validated by tremor.core.config (pydantic, extra=forbid)
src/tremor/
  core/        config, logging, paths, seeds, timing     <- foundation, used by every layer
  ingest/      announcements, pdfs, prices, master       Layer 1  (Phase 1)  -> data/raw
  prep/        clean, align, labels                      Layer 2  (Phase 2)  -> data/processed/events
  features/    structured, text                          Layer 3  (Phases 3-4)
  models/      base, baselines, tree_scratch, gbm_scratch, boosted   Layer 4 (Phases 2,3,5)
  validation/  walkforward, metrics, calibration         Layer 4  (Phases 3,6)
  explain/     shap_report, ablations                    Layer 5  (Phase 6)
  backtest/    engine, costs                             Layer 5  (Phase 6)
  pipeline/    data, train, evaluate                     orchestration of the 3 commands
  cli.py       `tremor data | train | eval | info`       the ONLY place that loads config / sets up logging / seeds
app/           Streamlit, read-only                      Layer 6  (Phase 7)
tests/         unit/ leakage/ integration/ fixtures/
infra/         docker/ scripts/ ci/
docs/          spec, architecture, requirements, decisions, plans, audits, guides, runbooks
memory/        CURRENT_STATE.md + dated changelog
```

Every module's docstring states its **Phase, Requirements, In, Out and Rule**. Keep it accurate.
Data contracts: [`docs/architecture/data-contracts.md`](docs/architecture/data-contracts.md).

## 6. Commands

| Task | Local (make) | Windows without make | Docker |
| --- | --- | --- | --- |
| Install | `make install` | `.\infra\scripts\tremor.ps1 install` | `make docker-build` |
| Pipeline | `make data train eval` | `tremor.ps1 data` etc. | `make docker-data` etc. |
| Fast tests | `make test-fast` | `tremor.ps1 test-fast` | — |
| All checks (CI parity) | `make check` | `tremor.ps1 check` | `make docker-test` |
| Leakage tests | `make test-leakage` | `tremor.ps1 test-leakage` | — |
| Dashboard | `make app` | `tremor.ps1 app` | `make docker-app` |

## 7. Coding conventions

- Python **3.11**, full **type hints**, `mypy --strict` on `src/`, **ruff** clean (line length 100).
- `log = get_logger(__name__)` in every module; **no `print`** in `src/` (ruff T20 enforces).
  Wrap each pipeline stage in `with log_stage("layer.step", **ctx) as s:` and record `rows_in/rows_out`.
  Log every dropped row count with a reason. Details: [`docs/guides/logging.md`](docs/guides/logging.md).
- Pass `TremorConfig` (or a sub-config) down explicitly. Library code never reads env vars or YAML.
- Pure functions over DataFrames where possible; I/O at the edges (`pipeline/` and collectors).
- Parquet for every table, read with DuckDB/pandas via `tremor.core.paths.table_path`.
- Notebooks are for exploration only; logic that matters moves to `src/` with a test.
- New dependency → add to the right extra in `pyproject.toml` and note it in the changelog.

## 8. Testing rules

- **TDD per phase:** each phase has skipped placeholder tests describing its acceptance checks.
  Un-skip → watch it fail → implement → green. Never delete a placeholder; implement it.
- Markers: `leakage`, `integration`, `slow`, `network`. Tests never hit the network unless
  marked `network` (an autouse fixture blocks sockets). CI never runs `network`.
- Leakage tests must include a **canary**: a deliberately leaky feature that must make the test fail.
- A phase is done only when its **exit criteria** in the phase plan are met *and* `make check` is green.
  Details: [`docs/guides/testing.md`](docs/guides/testing.md).

## 9. When unsure

- Open decisions live in [`docs/decisions/open-decisions.md`](docs/decisions/open-decisions.md).
  Do not silently pick an answer to an open decision; propose it, and record it as an ADR once the owner agrees.
- Prefer the smaller, honest result over the impressive, unverified one.
- Out of scope: live trading, intraday data, order execution, investment advice.
