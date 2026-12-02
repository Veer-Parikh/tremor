# ADR-0013: Derive the collection universe from announcements and the BSE master

- **Status:** Accepted
- **Date:** 2026-12-01
- **Deciders:** project owner
- **Supersedes:** none
- **Related:** Phase 1, F3, F4, N1

## Context

The price collector needs a reproducible ticker list tied to the project's BSE announcement
coverage. A fixed liquid subset would omit companies that appear in the announcements being
studied.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| Fixed liquid subset | Smaller, faster collection | Excludes announcement companies and adds a manually maintained universe |
| Announcement scrip codes intersected with the latest master | Reproducible from saved project data and avoids unresolved BSE codes | The collected universe changes as announcements or master snapshots are added |

## Decision

`data.universe` defaults to `announcements`. The collector uses distinct scrip codes in stored
announcements that also exist in the latest saved BSE master snapshot. A bounded ticker limit is
available only for explicitly limited collection runs.

This defines collection scope only; downstream event eligibility and features must not use
information that was unavailable at each event's `t0`.

## Consequences

The saved announcement and master tables determine the collection universe. Missing master matches
are excluded rather than mapped speculatively, and changes to either input can change later
collection runs.
