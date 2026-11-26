# ADR-0011: Structured logging with run ids

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** AGENTS.md

## Context

Pipeline runs are long and multi-stage; failures and dropped rows must be traceable to a run and to its artifacts.

## Decision

Stdlib `logging` under the `tremor` namespace, configured only by entry points. Console output is human-readable (or JSON in containers); the rotating file log `logs/tremor.log` is always JSON lines. Every record carries a `run_id`. Stages are wrapped in `log_stage(...)` which logs start, duration, counts and failures.

## Consequences

No `print` in `src/` (ruff T20). Artifacts should embed the `run_id` that produced them.
