# ADR-0035: Relocate local Windows storage without changing resume identity

- **Status:** Accepted
- **Date:** 2026-12-09
- **Related:** N2, N3, ADR-0021, ADR-0023

The operator moved collection and research data to D after the C volume ran out
of space. On this Windows host, keep the checkout's stable, relative storage
names and use directory junctions to separate collector and research data
directories on D. The backfill signature includes configured paths. Keeping
those path values stable preserves the ability to resume the existing checkpoint.

Use `TREMOR_STORAGE_ROOT` in the local Compose environment to bind the physical
folders directly. The portable Compose default continues to use checkout storage.
Update machine-local snapshots that already use absolute paths to their new
locations. Verify copies against source inventories and per-file hashes before cutover.
