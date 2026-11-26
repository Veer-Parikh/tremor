# Phase 4: Text features

| Field | Value |
| --- | --- |
| Status | Not started |
| Effort | Week 2, about 1 day |
| Requirements | F7, N1, N5 |
| Depends on | Phase 3 exit criteria |
| Source | `docs/spec/tremor-spec.md` §Phase 4 |

## Goal

Text signal from headline and PDF text, measured honestly against structured-only.

## Build (task list — tick as you go)

- [ ] TF-IDF on headline + PDF text, fitted per training fold (`features/text.py`)
- [ ] Sentence embeddings cached to disk (deterministic)
- [ ] Category encodings
- [ ] Enable the `embeddings` extra: `pip install -e ".[embeddings]"` locally; set build arg `INSTALL_EMBEDDINGS=true` for the Docker `runtime` image (CPU torch)

## Files to create / touch

- `src/tremor/features/text.py`
- `tests/leakage/test_leakage.py`

## Tests (write first, watch fail, then implement)

- [ ] TF-IDF vocabulary fitted on training folds only
- [ ] Embedding cache returns identical vectors on rerun

## Exit criteria (done when)

Logistic regression with text features is compared against structured-only, and the result is documented either way (audit or ADR).

Also required: `make check` green; changelog entry; `memory/CURRENT_STATE.md` updated.

## Risks and mitigations

- Embeddings are the only heavy step (N5) → cache, CPU model

## Notes / handoff log

_Append dated notes here while the phase is active (decisions in progress, gotchas, partial results)._
