# Phase 1: Data gathering

| Field | Value |
| --- | --- |
| Status | Stage 5 complete. Stage 2 and final quality checks open. |
| Effort | Week 1, about 3 days |
| Requirements | F1, F2, F3, F4, N3, N4, N7 |
| Depends on | Phase 0 exit criteria |
| Source | `docs/spec/tremor-spec.md` §Phase 1 |

## Goal

The raw zone holds announcements, PDFs, prices (raw + adjusted) and a point-in-time company master for the full range.

## Build (task list — tick as you go)

- [x] Settle historical window D1 (ADR-0019)
- [x] BSE client wrapper + one-day raw schema probe (observed field mapping confirmed before Step 2)
- [x] BSE announcement collector (`ingest/announcements.py`), extend the existing notices scraper
- [x] PDF downloader + parser with headline fallback (`ingest/pdfs.py`)
- [x] Step 6C PDF tiers and historical survivorship checkpoint
- [x] Step 6D bounded runs, archive-first routing, and results-season checkpoint
- [x] Correct the historical dates, price lookback, and PDF priority tiers
- [x] Step 7 ten-company shares and sector source probe
- [x] Approve Step 7 source recommendation before implementing production datasets
- [x] Implement Step 7B fundamentals, six-stage offline plan, and bounded verification
- [x] Implement the Step 8 resumable runner, isolated canary, status, and stop rules
- [x] Review the first canary and implement the Step 8B fixes
- [x] Review the historical stop and implement Step 8C stage-local recovery
- [x] Confirm the historical checkpoint resumes cleanly with the new recovery rules
- [x] Move the historical checkpoint to D and verify the original resume signature
- [x] Price collector for stocks + configured benchmarks, raw and adjusted (`ingest/prices.py`)
- [x] Dated BSE company master, Yahoo ticker map and observed corporate actions (`ingest/master.py`)
- [x] Complete the historical Stage 5 tier 1a attachment run (2026-12-15)
- [ ] Shared HTTP session: delay, retries (tenacity), identifiable User-Agent, on-disk cache
- [x] Wire into `pipeline/data.py`
- [ ] Run the whole chain on **one month** of data first, then scale

## Files to create / touch

- `src/tremor/ingest/*`
- `src/tremor/pipeline/data.py`
- `tests/unit/test_data.py`
- `tests/fixtures/`

## Tests (write first, watch fail, then implement)

- [x] Announcement schema and unique-id tests
- [x] Duplicate-id and collector-rerun tests
- [ ] Hand-check 20 announcements against the exchange site (record in an audit)
- [ ] Prices: no negative values; a known split is adjusted correctly
- [ ] Rerun fetches nothing new (N3)

## Exit criteria (done when)

Raw zone holds announcements, PDFs and prices for the full range, and a rerun fetches nothing new.

Also required: `make check` green; changelog entry; `memory/CURRENT_STATE.md` updated.

## Risks and mitigations

- NSE throttling → BSE only (ADR-0007)
- yfinance gaps → validate a sample against bhavcopy; keep raw + adjusted
- Inconsistent timestamps → store feed time and parsed time

## Notes / handoff log

_Append dated notes here while the phase is active (decisions in progress, gotchas, partial results)._

- 2026-12-01: Captured one BSE page for 2026-11-30 (50 rows; ROWCNT 650; 13 pages estimated).
  Raw sample is ignored by git at `data/raw/probe/bse_announcements_sample.json`.
- 2026-12-01: Implemented the announcements collector. Real backfill covered 2026-11-27
  (621 rows / 13 pages), 2026-11-30 (650 / 13), and 2026-12-01 (104 / 3); second run stored
  zero rows. One attachment URL returned HTTP 200 with `application/pdf`.
- 2026-12-01: Backfill now supports weekends, uses complete IST calendar-day request bounds, and
  leaves the current date pending until 21:30. Weekend-inclusive check fetched 2026-11-28
  (245 rows / 5 pages) and 2026-11-29 (34 / 1). The 2026-12-01 ROWCNT changed 118 -> 119 while
  paging, so it remains pending for a later refetch; 104 prior rows remain stored.
- 2026-12-01: Added observed-field BSE security and action snapshots, Yahoo daily prices with
  `.BO`-first / `.NS` fallback, configured benchmarks, BSE SENSEX comparison, trading calendar and
  non-destructive price checks. The one-year checkpoint report is
  [`reports/price_quality_2026-12-01.csv`](../../../reports/price_quality_2026-12-01.csv):
  all 10 companies used `.NS` fallback; 3,453 total price rows have 17 quality flags. The master
  snapshot has `INDUSTRY` null in the observed records. Full tests and strict lint/type checks pass;
  PDF collection, manual announcement audit and full-chain exit criteria remain open.
- 2026-12-01: Direct `.BO` probes confirmed empty Yahoo responses rather than a MultiIndex parsing
  issue. Downloaded the NSE equity master, rebuilt the ten-company map from unique ISIN matches,
  and recorded exact flag dates and candidate calendars in
  [`docs/audits/2026-12-01-step-3-identity-calendar.md`](../../audits/2026-12-01-step-3-identity-calendar.md).
  The existing Yahoo-union calendar remains unchanged.
- 2026-12-01: Added a provider interface, moved Yahoo collection behind it, and implemented the
  documented IndianAPI provider, three-ticker probe, and provider close cross-check command.
  Official docs do not specify full OHLCV or split adjustment; `yfinance` remains the configured
  default and the provisional recommendation is cross-check-only. Live probe/comparison awaits an
  `INDIANAPI_KEY`; generated report is
  [`reports/prices_crosscheck_20261201T125216+0530.md`](../../../reports/prices_crosscheck_20261201T125216+0530.md).
  Windows CI-parity check: 78 passed, 15 skipped; Ruff and strict mypy passed.
- 2026-12-01: Resolved Step 3B price-data issues: the official-calendar union contains 247 dates;
  off-calendar zero-volume rows and the BANKINDIA missing bar are recorded in DQ outputs. The
  10-ticker/30-session Yahoo-versus-BSE bhavcopy check is in
  [`reports/prices_crosscheck_20261201T131229+0530.md`](../../../reports/prices_crosscheck_20261201T131229+0530.md).
  Full-master mapping and the HEG demerger-date investigation are recorded in the Step 3B audits.
  Windows CI-parity check: 91 passed, 15 skipped; Ruff and strict mypy passed.
- 2026-12-01: Wired the Step 5 CLI and ordered data pipeline, added DQ reporting/flags and
  documented the commands and known limits. The bounded 2026-11-24–30 run produced 705 master
  rows, 5 corporate actions, 3,109 announcement rows (65 pages, 0 retries), and 92 price rows
  across 20 companies plus three indices. DQ reported zero price flags; calendar coverage remained
  247 dates. A calendar-window guard prevents a short incremental run from treating dates outside
  its stored/requested range as missing. Windows CI-parity check: 103 passed, 15 skipped; Ruff and
  strict mypy passed. GNU Make is unavailable, so the equivalent bounded CLI command was used;
  no long backfill was run.
- 2026-12-01: Expanded the BSE master across all 24 package-accepted groups (5,134 securities),
  recorded week-level universe coverage and the 70 announcement scrip codes absent from that
  master, and added the separate configured in-universe announcements view. Implemented the
  serial, resumable PDF downloader with immutable raw storage, AttachHis fallback, manifest,
  capped extraction and offline fixture coverage. Historical probing found AttachLive 404 and
  AttachHis 200 PDF for all 18 sampled links over six years; Yahoo `ICICIBANK.NS` history begins
  2002-07-01. The stored-week run processed 974 in-universe rows (965 PDFs saved; 5 without
  attachments; 4 over the configured size cap), with 947 text extractions and 18 no-text results.
  At the observed mean size, three-year storage is estimated at 143.93 GiB. See the audit for the
  ten text examples, calendar checks and HEG conclusion. Evidence:
  [`docs/audits/2026-12-01-step-6-universe-pdfs.md`](../../audits/2026-12-01-step-6-universe-pdfs.md)
- 2026-12-01: Set the universe to A/B with T/Z excluded, retained active-only in-universe filtering,
  and extended the master/map to active, suspended and delisted securities. The stored week has
  2,002 in-universe rows / 1,009 companies; the observed-category scope retains 1,416 rows / 805
  companies and 1,401 attachments. The bounded PDF pass yielded 1,357 extraction-status `ok`, 41
  `no_text`, and three `too_large` extraction records; 50 deterministic sample PDFs remain on disk.
  Added CID/readability/body-text fields, category-scope docs, survivorship limits, and exclusion of
  action-related plus unresolved suspect-price windows from labels. See
  [`docs/audits/2026-12-01-step-6b-universe-pdfs.md`](../../audits/2026-12-01-step-6b-universe-pdfs.md).
  Full CI-parity check: 115 passed, 15 skipped; Ruff, strict mypy and formatting passed.
