# Step 6D audit — backfill readiness

- **Date:** 2026-12-02
- **Auditor:** Codex

## Archive cutoff probe

Selected the first three distinct PDF filenames on page 1 of each BSE announcement date.
Issued serial streamed GETs to both endpoints with 1.5-second spacing and checked HTTP status,
content type, and the `%PDF-` header. Only the opening bytes were inspected. Probe evidence is
in the local `artifacts/step6d/pdf_probe.jsonl`.

| Age (days) | Announcement date | AttachLive | AttachHis |
| ---: | --- | --- | --- |
| 30 | 2026-11-02 | 3/3 valid PDFs | 3/3 valid PDFs |
| 60 | 2026-10-03 | 3/3 HTTP 404 | 3/3 valid PDFs |
| 90 | 2026-09-03 | 3/3 HTTP 404 | 3/3 valid PDFs |
| 180 | 2026-06-05 | 3/3 HTTP 404 | 3/3 valid PDFs |
| 365 | 2025-12-02 | 3/3 HTTP 404 | 3/3 valid PDFs |

Archive-first starts at age 31 days. The probe brackets the live endpoint transition
between the 30- and 60-day samples. See [ADR-0018](../decisions/0018-pdf-archive-first.md).

## Bounds and isolated state

Backfills default to `data.end_date`. An explicit `--end-date` can extend or shorten
that range. The collector never requests dates after the current IST date. Every run logs its
effective start and end, requested end, end source, day count and state path before fetching.
A keyboard interruption records an unfinished day as pending.

| Date | Completed | Pending | Failed |
| --- | --- | --- | --- |
| 2023-03-21 | yes | no | no |
| 2023-03-22 | yes | no | no |
| 2023-03-23 | yes | no | no |
| 2023-03-24 | no | yes | no |

The Step 6C state had no March 24 entry. Seven raw pages were present, and page 1 declared
686 rows. Added March 24 to pending in `artifacts/step6c/announcements.json`; its
`last_completed_day` stays March 23. The default `artifacts/state/announcements.json`
was absent before and after the repair. The results-week run used its own
`artifacts/step6d/announcements.json`.

## Results-week volume

Run `20261202T064342Z-c5ecde` requested November 9–13, 2026 inclusive and completed
all five days, with 134 pages and zero retries. No PDF or price collection ran for the
results-week sample. Both comparisons use the saved all-status BSE master and NSE mapping
from the Step 6C analysis, along with the same active A/B NSE-listed universe.

| Measure | Quiet sample, seven observed dates | Results sample, five weekdays |
| --- | ---: | ---: |
| All announcement rows | 3,109 | 6,524 |
| In-universe rows | 2,002 | 3,514 |
| Tier 1 rows (with attachments) | 437 (424) | 1,666 (1,654) |
| Tier 2 rows (with attachments) | 979 (977) | 973 (973) |
| Outside PDF scope | 586 | 875 |
| Exact `Result` / `Financial Results` pair in universe | 3 | 446 |

## Tier 1 projection and config review

The configured 1,400 days are exactly 200 weeks. The entire window is already older than
the archive-first cutoff. Request times assume one request per attachment at 1.5 seconds,
with extra time required for fallback, retries, transfers beyond the spacing, and parsing.

| Scenario | Attachment rate | Projected PDFs | Request spacing time |
| --- | ---: | ---: | ---: |
| Quiet week | 424 / 7 = 60.6 per calendar day | 84,800 | 35.3 h |
| Results-week weekdays + observed quiet weekends | (1,654 + 25) / 7 = 239.9 per calendar day | 335,800 | 139.9 h |
| Every calendar day at the raw results-week weekday rate | 1,654 / 5 = 330.8 per day | 463,120 | 193.0 h |

The first two scenarios give an indicative planning range of **84,800–335,800 PDFs**.
The upper scenario assumes every weekday looks like these five results weekdays; the
raw weekday extrapolation is a separate stress case. Two sampled weeks cannot establish
the historical season mix. At the quiet rate, archive-first reduces the prior two-request
scenario from 70.7 to 35.3 hours.

The validated config snapshot for approval is `artifacts/step6d/config-freeze.yaml`.
The proposed dates remain open under D1 until approved. No historical backfill was started.

Verification passed with 119 tests passed and 15 skipped. Ruff lint and format, strict
mypy, and `git diff --check` passed.
