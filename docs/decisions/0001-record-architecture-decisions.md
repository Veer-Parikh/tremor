# ADR-0001: Record architecture decisions as ADRs

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** AGENTS.md

## Context

Several assistants (Claude, Codex, Copilot) and humans will work on Tremor across sessions. Without a written trail, decisions get silently re-litigated or reversed.

## Decision

Every architectural or methodological decision is recorded as a numbered ADR in `docs/decisions/` using `0000-template.md`. ADRs are immutable once Accepted; to change one, write a new ADR that supersedes it and update the old one's status line only.

## Consequences

Small overhead per decision. Agents must read the index (`README.md`) at session start (AGENTS.md §2).
