# Phase 7: Frontend dashboard

| Field | Value |
| --- | --- |
| Status | Not started |
| Effort | about 2 to 3 days |
| Requirements | F13 |
| Depends on | Phase 6 exit criteria |
| Source | `docs/spec/tremor-spec.md` §Phase 7 |

## Goal

A read-only Streamlit dashboard over saved artifacts.

## Build (task list — tick as you go)

- [ ] Overview page (headline numbers)
- [ ] Announcement explorer (filter by symbol, date, category; score + top SHAP features)
- [ ] Model report (results table, calibration plot, ablations)
- [ ] Backtest (equity curve, trade table)
- [ ] Docker `app` service verified

## Files to create / touch

- `app/streamlit_app.py`
- `app/pages/*`
- `tests/fixtures/artifacts_small/`

## Tests (write first, watch fail, then implement)

- [ ] Streamlit `AppTest` loads every page from fixture artifacts
- [ ] No network calls
- [ ] Empty-data state handled

## Exit criteria (done when)

The app runs from a fresh clone after `make eval` (locally and via `make docker-app`).

Also required: `make check` green; changelog entry; `memory/CURRENT_STATE.md` updated.

## Risks and mitigations

- Scope creep → read-only, four pages, no training

## Notes / handoff log

_Append dated notes here while the phase is active (decisions in progress, gotchas, partial results)._
