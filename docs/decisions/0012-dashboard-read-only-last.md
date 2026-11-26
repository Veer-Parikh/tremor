# ADR-0012: Read-only Streamlit dashboard, built after evaluation

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** docs/spec/tremor-spec.md §Scope and fixed decisions

## Context

Dashboards invite scope creep that delays the evaluation work the project is judged on.

## Decision

Streamlit dashboard is built in Phase 7, only after Phase 6 exit criteria pass. It reads saved artifacts only: no network calls, no training.

## Consequences

Requires artifacts to be saved in stable, documented formats by Phase 6.
