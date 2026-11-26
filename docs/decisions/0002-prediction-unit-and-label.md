# ADR-0002: One announcement is the unit; two binary abnormal-move labels

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** docs/spec/tremor-spec.md §Scope and fixed decisions

## Context

Analysts triage filings one at a time. Raw returns mix in market-wide moves.

## Decision

Unit of prediction = one announcement. Abnormal return = stock return − benchmark return over the window, measured from the close before `t0`. Two binary labels: `label_1d`, `label_5d` = 1 if |abnormal return| > threshold. The threshold value is an open decision (D4) fixed in Phase 2 after inspecting class balance; a volatility-scaled threshold is an ablation.

## Consequences

Direction (up/down, three-class) is a stretch goal only. Labels are the only columns allowed to look forward.
