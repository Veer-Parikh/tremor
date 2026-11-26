# ADR-0010: Agent-agnostic instructions, docs and memory

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** AGENTS.md

## Context

Different assistants read different entry files (CLAUDE.md, AGENTS.md, copilot-instructions.md) and have no memory between sessions.

## Decision

`AGENTS.md` is the single canonical rulebook; other entry files point to it. `memory/CURRENT_STATE.md` holds the live snapshot and `memory/changelog/YYYY-MM-DD.md` holds an append-only, timestamped log of every change. `docs/` holds decisions, plans, audits, guides and runbooks.

## Consequences

Every session must end by updating the changelog (AGENTS.md §3).
