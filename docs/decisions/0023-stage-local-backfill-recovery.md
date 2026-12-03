# ADR 0023 — Recover backfill stages independently

- **Status** Accepted
- **Date** 2026-12-03
- **Updates** ADR-0021 and ADR-0022

## Context

The historical BSE stage stopped when individual transport attempts exceeded the old
failure threshold. It also interrupted the independent NSE stage. Resuming the BSE
day could discard usable cached pages because the checkpoint listed it as pending.

## Decision

Score the rolling breaker on final request outcomes after collector retries. Observe
consecutive HTTP 403/429 responses at the attempt level to trip immediately. Retain
host ownership and the stage checkpoint during bounded cooldowns. Resume only the
tripped stage, with independent stages continuing. Keep Ctrl-C and the invocation
deadline as global stop controls.

Accept a BSE day only after all expected numbered pages and exactly ROWCNT archived
source rows have been validated and normalized storage succeeds. Keep deduplication
by announcement ID and record its count separately. A transport interruption reuses
valid historical pages. A changed ROWCNT or inconsistent page size requires a fresh
daily snapshot.

## Consequences

Status exposes recovered retries, final failures, cooldowns, request spacing and
heartbeats. The old checkpoints migrate when resumed. Legacy attempt failures remain
visible as legacy counts. The offline plan can estimate remaining time from saved
progress.
