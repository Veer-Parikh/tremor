# Step 8C historical checkpoint and recovery

**2026-12-03 IST.** Read-only inspection of the stopped historical checkpoint, raw
and normalized announcements, NSE filing cache, and stage logs. No backfill,
ingest command, or live request was run.

## What stopped the run

The BSE AnnSubCategoryGetData transport timed out three times between 21:14:19 and
21:15:27 IST on 2026-12-02. Page 12 recovered after session restart. Page 25 was
retried, but the old attempt-level counter tripped at 3% against the 2% threshold
during its retry sequence. Both Stage 2 and Stage 3 recorded zero HTTP 403/429
responses. Stage 2 stopped because the old breaker shared the interruption signal
across stages.

## November 11, 2022

| Check | Saved value |
| --- | ---: |
| Archived pages | 24, pages 1–24 |
| Expected pages at 50 rows per page | 42 |
| Archived raw rows | 1,200 |
| Normalized rows | 0 |
| BSE ROWCNT on all cached pages | 2,055 |
| Marked complete | No, pending |

Page 12 is already cached. The historical resume can start at page 25 and needs
pages 25–42, representing 855 remaining exchange rows if the snapshot is stable.
Normalized storage is published after the day is complete.

## Completed-day integrity

Checked 314 completed days against their latest saved numbered pages. The legacy
state lists the completed dates and has no per-day ROWCNT. The audit therefore used
the ROWCNT recorded by BSE in each cached response and compared it with the page set,
archived rows and normalized Parquet rows. All completed days matched. Their caches
contain 5,465 pages and 265,316 rows, which also matches normalized Parquet storage
for those dates. The new day checkpoint records ROWCNT, expected and fetched pages,
archived rows, and the number of unique normalized announcement IDs.

## NSE resume

The saved Stage 2 progress reports 6,084 successful requests and approximately
52,116 pending. The revised estimate is 52,117 against the configured allowance of
58,201, because the calculation subtracts successful requests only. The frozen
eligible master has 2,327 companies. The shares checkpoint has 273 completed and
2,054 outstanding companies, with no failed companies and 5,894 cached filing
response files. Completed companies are skipped. The offline cache replay test
verifies that an unfinished company uses its existing filing-index and XML files and
requests only an uncached filing. The legacy config hash matched both saved modes.

## Remaining plan

| Stage | Remaining volume | Estimated hours |
| --- | ---: | ---: |
| 1. Master and mapping | 0 | 0.00 |
| 2. Shares and sector | 52,117 requests | 21.93 |
| 3. Announcements, low / blend / high | 19,111 / 21,801 / 28,078 pages | 8.85 / 10.09 / 13.00 |
| 4. Prices | Complete | 0.00 |
| 5. Tier 1a PDFs | 61,671 attachments | 37.69 |
| 6. DQ | Local reads | 0 request hours |
| **Remaining wall clock, low / blend / high** | | **46.54 / 47.78 / 50.69** |

Stage 2 uses 0.66 requests per second and Stage 3 uses 0.60 pages per second from
the historical run. Stage 5 uses 2.2 seconds per attachment from the canary.
The announcement blend assumes 30% results-heavy weekdays. Estimates exclude
cooldown, extra archive fallback work and DQ processing time.

See the [runbook](../backfill_runbook.md) for status and Windows sleep settings and
[ADR-0023](../decisions/0023-stage-local-backfill-recovery.md) for the recovery policy.

## Offline verification

150 tests passed and 15 were skipped with coverage reporting. Ruff lint and
formatting, strict mypy, and the Git diff whitespace check passed. Tests cover
final request outcomes, rate-limit trips, cooldown and resume limits, Stage 2
continuation during a Stage 3 trip, adaptive spacing, heartbeat, missing-page
resume, and skipping previously fetched NSE filings. Live recovery is unverified.
