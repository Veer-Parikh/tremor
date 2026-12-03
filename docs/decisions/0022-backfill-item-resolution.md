# ADR 0022 — Require backfill items to resolve before marking a stage complete

- **Status** Accepted
- **Date** 2026-12-02

## Decision

Before a collection stage fails for incomplete work, run one final pass against its existing cache and checkpoints. The run deadline and host failure limits still apply. Historical NSE archive filing HTTP 404 and 410 are terminal and stored against the quarter and URL. An empty index or a provider placeholder is recorded with its own reason. Missing shares remain unavailable for market-cap calculations.

The PDF canary target is limited by actual eligible attachment availability. Unresolved request failures block stage completion. Terminal attachment failures are counted against the configured share. DQ runs over available outputs after failed prerequisites and is marked partial so it cannot open the canary-first gate.

## Consequences

Cumulative HTTP attempt counters preserve recovered failures. Stage status reflects unresolved records after the final pass. A canary can resume with passed stages intact after migrating its old progress signature.
