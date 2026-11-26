# ADR-0007: BSE-only core; NSE as a stretch goal

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** docs/spec/tremor-spec.md §Scope and fixed decisions

## Context

NSE blocks or throttles scraping; BSE is more accessible.

## Decision

Core pipeline uses BSE announcements on a liquid subset first. NSE is added only after Phase 6 exit criteria pass.

## Consequences

`data.exchanges` already accepts `NSE` so the schema does not change later.
