# ADR-0020: Store filing availability and one NSE sector taxonomy

- **Status:** Accepted
- **Date:** 2026-12-02
- **Deciders:** Project owner
- **Related:** F4, N1, N4

## Decision

Use NSE quarterly XBRL shares and retain the reported quarter date, filing/revision
availability and raw evidence. Use the observed publication timestamps when present,
otherwise use the reported date plus 21 days and mark that assumption. Select only
records strictly before the requested IST date. The fallback is a verified earlier
filing, adjusted only for verified effective corporate actions. Use neither a
rollback from a future snapshot nor current shares in the point-in-time result.

Use the current NSE sector taxonomy when no dated label exists, with
`sector_source=current_snapshot`. The Nifty index constituent file's observed
`Industry` label matches the sector level returned by NSE's current company quote.
The available BSE master did not supply usable industry labels for the saved cohort.

## Consequences

Market cap needs a verified basis for the previous official-session close. A missing
bar, split basis, or share-class reconciliation can leave the value missing. The
21-day fallback is an assumption, so DQ/model diagnostics should retain and inspect
its provenance. Current sector labels can change and must retain their snapshot date.
