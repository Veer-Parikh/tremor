# Phase 8: Packaging, documentation, final checks

| Field | Value |
| --- | --- |
| Status | Not started |
| Effort | about 2 days |
| Requirements | F14, N2, N8 |
| Depends on | Phase 7 exit criteria |
| Source | `docs/spec/tremor-spec.md` §Phase 8 |

## Goal

A reproducible, explainable release.

## Build (task list — tick as you go)

- [ ] README: problem, method, results table (rendered from `reports/results.csv`), plots, limitations
- [ ] Blog post; resume line with the real N
- [ ] Final audit in `docs/audits/`
- [ ] Tagged release

## Files to create / touch

- `README.md`
- `docs/**`
- `reports/results.csv`

## Tests (write first, watch fail, then implement)

- [ ] Fresh clone + fresh venv: the three commands produce the same results table
- [ ] Same command twice → identical output hashes (N2)
- [ ] Fresh clone via Docker produces the same table

## Exit criteria (done when)

You can explain why random-split validation would have inflated the results and show the number that proves it.

Also required: `make check` green; changelog entry; `memory/CURRENT_STATE.md` updated.

## Risks and mitigations

- Hand-typed numbers in README → generate them (N8)

## Notes / handoff log

_Append dated notes here while the phase is active (decisions in progress, gotchas, partial results)._
