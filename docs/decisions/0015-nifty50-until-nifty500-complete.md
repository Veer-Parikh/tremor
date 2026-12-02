# ADR-0015: Use Nifty 50 until Nifty 500 covers the official calendar

- **Status:** Accepted
- **Date:** 2026-12-01
- **Deciders:** project owner
- **Supersedes:** ADR-0003
- **Related:** ADR-0004, ADR-0007, ADR-0014

## Context

The official trading calendar is the union of the BSE SENSEX archive and `^NSEI`, excluding the
current incomplete session. It contains 247 dates from 2025-12-01 through 2026-11-30, including
the 2026-02-01 Budget session and 2026-11-08 Muhurat session. The saved `^CRSLDX` Nifty 500 series
does not cover 2026-01-01 or either special Sunday. Missing benchmark observations make abnormal
returns unavailable on otherwise valid trading sessions.

## Decision

Set `market.benchmark` to `^NSEI` while `^CRSLDX` has any missing date in the official trading
calendar. Keep `^CRSLDX` and `^BSESN` as additional collected series. Reassess the primary
benchmark only after `^CRSLDX` covers every date in the official calendar.

## Consequences

The active benchmark temporarily represents Nifty 50 rather than the Nifty 500 universe. The
decision is a data-availability fallback, not a change to the project’s preferred broad-market
benchmark. Benchmark coverage must be checked against the official calendar before restoring
`^CRSLDX` as primary; no price bars are forward-filled.
