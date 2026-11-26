# Phase 3: Walk-forward harness and structured features

| Field | Value |
| --- | --- |
| Status | Not started |
| Effort | Week 2, about 2 days |
| Requirements | F7, F8, F9, N1 |
| Depends on | Phase 2 exit criteria |
| Source | `docs/spec/tremor-spec.md` §Phase 3 |

## Goal

An honest evaluation harness and a logistic baseline scored walk-forward, with the random-split score beside it.

## Build (task list — tick as you go)

- [ ] Expanding-window splitter with purge and embargo (`validation/walkforward.py`)
- [ ] Metrics: PR-AUC, precision@k, Brier (`validation/metrics.py`)
- [ ] Structured features: market cap, sector, order size / market cap, prior volume spike, recent volatility (`features/structured.py`)
- [ ] Logistic regression baseline (`models/baselines.py`)
- [ ] Save fold predictions to `artifacts/`; results row to `reports/results.csv`

## Files to create / touch

- `src/tremor/validation/*`
- `src/tremor/features/structured.py`
- `src/tremor/models/baselines.py`
- `tests/leakage/test_leakage.py`

## Tests (write first, watch fail, then implement)

- [ ] Every train date precedes every test date
- [ ] Embargo gap respected
- [ ] Leakage test: delete all prices after `t0` → features unchanged
- [ ] Canary: a deliberately leaky feature must make that test fail

## Exit criteria (done when)

Logistic regression has walk-forward scores saved, with the random-split score for the same model beside it so the inflation gap is visible.

Also required: `make check` green; changelog entry; `memory/CURRENT_STATE.md` updated.

## Risks and mitigations

- Overlapping 5-day windows → purge ≥ 5 days (enforced in config)

## Notes / handoff log

_Append dated notes here while the phase is active (decisions in progress, gotchas, partial results)._
