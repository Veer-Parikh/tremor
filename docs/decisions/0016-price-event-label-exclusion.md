# ADR-0016: Exclude action-related and unresolved suspect-price windows from labels

- **Status:** Accepted
- **Date:** 2026-12-01
- **Deciders:** Project owner
- **Supersedes:** None
- **Related:** F6, N1, Phase 2; `price_checks.py`, `prep/labels.py`

## Context

Large close-to-close moves can reflect corporate-action mechanics or an unverified price-series
discontinuity rather than an ordinary market move. Raw and normalized price observations must
remain auditable, but labels should not treat those dates as valid return paths. The HEG 2026-09-07
demerger-related move demonstrates that Yahoo `Adj Close` does not reliably correct all corporate
action discontinuities; see [`../audits/hegam_2026-09-07.md`](../audits/hegam_2026-09-07.md).

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| Keep all flagged windows in the label cohort | Maximizes sample size | Risks labeling corporate-action repricing as an ordinary abnormal move |
| Exclude only unresolved unexplained moves | Preserves action-related events | Known corporate-action discontinuities still contaminate return windows |
| Exclude action-related and unresolved suspect windows | Prevents both known and unresolved discontinuities from defining labels; preserves source data | Reduces the usable event cohort |

## Decision

Keep all source price rows and event flags. Mark threshold-exceeding moves near corporate-action
evidence as `action_related`; mark other threshold-exceeding moves as `suspect_unadjusted`.
Exclude an event from labels if any required trading session in `[t0-1, t0+horizon]` touches an
`action_related` date or an unresolved `suspect_unadjusted` date. The exclusion is a separate
eligibility result with a reason; it does not delete or rewrite the event or price data.

## Consequences

The label builder must consume `price_event_flags`, and tests must cover both action-related
discontinuities and unresolved suspect moves. The price-event table remains the audit source, while
eligible/unusable event outputs explain why a window was excluded.
