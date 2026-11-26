# Phase 2: Clean, align, label, majority baseline

| Field | Value |
| --- | --- |
| Status | Not started |
| Effort | Week 1, about 2 days |
| Requirements | F5, F6, F8 (majority) |
| Depends on | Phase 1 exit criteria |
| Source | `docs/spec/tremor-spec.md` §Phase 2 |

## Goal

A labelled `events` table with `t0`, 1d/5d abnormal returns and labels; class balance reported; majority baseline saved.

## Build (task list — tick as you go)

- [ ] Cleaning and dedupe (`prep/clean.py`), logging every dropped row with a reason
- [ ] Timestamp alignment to `t0` with an exchange holiday calendar (`prep/align.py`)
- [ ] 1d and 5d abnormal returns + labels (`prep/labels.py`)
- [ ] Plot return distribution; choose threshold (D4 → ADR)
- [ ] `notebooks/01_data_quality.ipynb`, `02_label_exploration.ipynb`
- [ ] Majority-class baseline with metrics recorded

## Files to create / touch

- `src/tremor/prep/*`
- `src/tremor/models/baselines.py`
- `notebooks/`
- `tests/unit/test_data.py`

## Tests (write first, watch fail, then implement)

- [ ] Table-driven alignment tests: 15:29 vs 15:31, Friday evening, market holiday
- [ ] Abnormal return hand-computed for three events
- [ ] Labels use only prices from `t0` onward; base is the close before `t0`

## Exit criteria (done when)

`events` table with labels exists, class balance is reported per horizon, and baseline numbers are saved.

Also required: `make check` green; changelog entry; `memory/CURRENT_STATE.md` updated.

## Risks and mitigations

- Too few large-move events → longer range, lower threshold, compare class weights

## Notes / handoff log

_Append dated notes here while the phase is active (decisions in progress, gotchas, partial results)._
