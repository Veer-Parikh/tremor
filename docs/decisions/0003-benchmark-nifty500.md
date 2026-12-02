# ADR-0003: Nifty 500 benchmark, switchable in config

- **Status:** Superseded by ADR-0015
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** docs/spec/tremor-spec.md §Scope and fixed decisions

## Context

Tremor's universe includes small and mid caps, which Nifty 50 represents poorly.

## Decision

Benchmark = Nifty 500, selected through `market.benchmark` in `config/config.yaml`.

This decision was temporarily superseded on 2026-12-01 by ADR-0015 after the Nifty 500 series
was found to miss dates in the official BSE-plus-`^NSEI` trading calendar.

## Consequences

Benchmark series must be collected alongside stock prices (F3). Switching benchmark requires re-running `make data`.
