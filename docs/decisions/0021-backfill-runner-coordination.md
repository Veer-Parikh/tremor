# ADR-0021: Coordinate historical stages by host and checkpoint

- **Status:** Accepted
- **Date:** 2026-12-02
- **Deciders:** Project owner
- **Related:** N2, N3, N7

## Decision

Freeze the active A/B NSE-ISIN cohort during master preparation. Run NSE fundamentals,
BSE announcements, and Yahoo prices concurrently after that stage. Start BSE PDF
retrieval when announcements finish. Run DQ after every dependent stage completes.

Use OS-held per-host locks and a separately locked, atomically replaced progress
file. A stopped stage resumes from the underlying collector artifacts. Keep canary
artifacts isolated while sharing host locks. Require a successful canary before the
historical run only when the operator uses `--canary-first`.

## Consequences

Host conflicts surface without starting new requests. Rate limits and elevated
failure rates stop the combined invocation. HTTP counts, elapsed times, and ETA
are available from the saved progress. See the [runbook](../backfill_runbook.md).
