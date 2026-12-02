# Step 6C audit — PDF tiers and historical survivorship

- **Date:** 2026-12-02
- **Auditor:** Codex
- **Announcement run:** `20261202T062432Z-549ba5`

## Sources and method

Applied the same current A/B, active, NSE-listed filter to both publication windows. Used
the December 1, 2026 all-status BSE master (5,134 active, 1,252 suspended, 4,626 delisted),
the saved NSE equity master for unique ISIN counts, and saved normalized Yahoo bars from the
main and previous checkpoint interim folders. Codes absent from all BSE statuses have no
snapshot ISIN. Both row and distinct-code denominators are reported in
[Known limits](../known_limits.md#historical-survivorship-checkpoint).

| BSE dissemination date (IST) | Normalized rows | Pages |
| --- | ---: | ---: |
| 2023-03-13 | 460 | 10 |
| 2023-03-14 | 469 | 10 |
| 2023-03-15 | 529 | 11 |
| 2023-03-16 | 582 | 12 |
| 2023-03-17 | 602 | 13 |
| 2023-03-18 | 256 | 6 |
| 2023-03-19 | 25 | 1 |
| 2023-03-20 | 560 | 12 |
| Total | 3,483 | 75 |

All eight requested dates completed with zero retries. The existing backfill CLI uses the
current day as its upper bound even with a configured end date. The process was interrupted
after completing March 21–23 and fetching seven pages for March 24. Those dates are excluded
from all comparisons. Raw pages remain immutable and the run's normalized data and state
are isolated under `artifacts/step6c/`. No PDFs or prices were requested.

## Findings

March 2023 loses 218 rows (6.26%) to active-master absence, compared with 148 (4.76%) in the
saved November 2026 sample. Of 114 March codes missing from the active master, 56 are
suspended and 53 are delisted in the current snapshot. The overall filter excludes 35.26%
and 35.61% of the two samples, respectively.

The stored November sample has 424 tier 1 and 977 tier 2 rows with attachments. The November
23 date has no saved fetch, so the rate uses seven observed dates. The
[PDF scope document](../pdf_scope.md#full-range-projection) records the exact category evidence,
projection assumptions and estimated request time.

## Verification

CLI help reports `--tier [1|2|all]` with default 1. Offline tests passed (116 passed,
15 skipped), including tier disjointness, scope exclusion and repeat-run preservation.
Ruff lint and format, strict mypy and `git diff --check` passed.
