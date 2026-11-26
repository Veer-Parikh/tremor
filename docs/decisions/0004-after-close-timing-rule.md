# ADR-0004: After-close announcements react on the next trading day

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** docs/spec/tremor-spec.md §Scope and fixed decisions

## Context

Announcements published after market close cannot move that day's close. Mapping them to the same day is the most common silent leakage in event studies.

## Decision

An announcement timestamped strictly after 15:30 IST, or on a non-trading day, maps to the next trading day `t0`. 15:29 → same day, 15:31 → next. Feed time and any parsed time are both stored.

## Consequences

Requires an exchange trading calendar with holidays. Table-driven tests cover 15:29/15:31, Friday evening and a market holiday.
