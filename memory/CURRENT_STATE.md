# Current state

_Last updated: 2026-12-16 12:46 IST by Codex_

## Research release

The December 16 [release summary](../docs/audits/2026-12-16-research-release.md)
identifies the verified research checkout, dashboard and source package.
The owner excluded collection from this release. The remaining steps below
belong to the collector, which stays separate.

## Phase

**Phase 1 — Data gathering: PDF target complete on D.** Stages 1, 3 and 4
are complete. Stage 2 saved 41,954 share rows and 2,326 sector rows. The
share checkpoint has zero unresolved companies, and `MAHSCOOTER` is the only
missing sector lookup. Stage 5 completed at 13:52 IST on December 15 with 59,485 successful extractions from 59,944 tier 1a attachments. Stage 2 still reports failure and Stage 6 remains partial. See the [cross-worktree progress report](../docs/audits/2026-12-15-project-progress.md) for the historical research release and remaining checks. The normal checkout's `.venv` points to the verified Python 3.11.18 runtime on D.
See the [December 9 migration audit](../docs/audits/2026-12-09-windows-storage-migration.md).
Plan: [`docs/plans/phases/phase-1-data-gathering.md`](../docs/plans/phases/phase-1-data-gathering.md)

## Done

- Added raw I/O helpers, typed config, BSE client wrapper, one-day response probe, and resumable
  announcement backfill/incremental collection with schedule.
- Mapped announcement fields only from the saved real sample; `DT_TM` is news time and `DissemDT`
  is the public dissemination time.
- Backfill includes weekends, uses full-day IST request bounds, and leaves today's date pending
  until 21:30. Raw pages remain immutable and normalized announcements are deduplicated.
- Added dated BSE security snapshots, observed corporate-action normalization, and announcement
  universe intersection with the latest saved master.
- Added Yahoo prices with a validated ISIN-derived NSE ticker map, configured daily benchmarks,
  BSE SENSEX comparison, incremental overlap/split refresh, and non-destructive DQ.
- The official trading calendar is the 247-date union of BSE SENSEX archive and `^NSEI` dates,
  excluding the incomplete current session. It retains the 2026-02-01 Budget and 2026-11-08 Muhurat
  sessions; off-calendar zero-volume stock rows are recorded then removed from clean prices.
- `^NSEI` is the temporary primary benchmark until `^CRSLDX` covers every official calendar date
  (ADR-0015). Probe findings are in [`docs/benchmark_probe.md`](../docs/benchmark_probe.md).
- Step 3 identity/calendar audit:
  [`docs/audits/2026-12-01-step-3-identity-calendar.md`](../docs/audits/2026-12-01-step-3-identity-calendar.md).
  All ten selected companies have unique ISIN matches and validated `.NS` tickers; no company lacks
  a price source. The quality report has 3,453 price rows and 14 flags after excluding zero-volume
  checks for indices. BSE's `INDUSTRY` remains nullable because observed master values were null.
- Direct `.BO` probes were empty for all five tested codes with both Yahoo calls; batch parsing was
  not the cause. HEGAM.NS is the same issuer as BSE 509631 by ISIN and name. The earlier identity
  and flag-date investigation is documented in the linked Step 3 audit.
- Added the `PriceProvider` interface, moved Yahoo into its provider module, and added the
  documented IndianAPI provider, probe, and close cross-check command. Official docs show only
  `Price` and `Volume` (not complete OHLCV); IndianAPI remains non-default and provisionally
  cross-check-only. Live probe and comparison are blocked because `INDIANAPI_KEY` is unavailable.
- Step 3B resolved the HEG 2026-09-07 demerger-related price move, added unresolved suspect-price
  event-window exclusion and missing-bar DQ behavior, and recorded the 2026-11-30 BANKINDIA gap.
  Audits: [`hegam_2026-09-07.md`](../docs/audits/hegam_2026-09-07.md) and
  [`2026-12-01-step-3b-price-data.md`](../docs/audits/2026-12-01-step-3b-price-data.md).
- Full active BSE master coverage: 5,134 securities, 2,508 unique NSE ISIN matches, 2,626 with no
  source (51.1492%). The full-master coverage run did not replace the active ticker map.
- Step 6 added full-group master expansion, configured in-universe announcement filtering, and a
  serial resumable PDF pipeline with immutable raw storage, AttachHis fallback, attempt manifest,
  bounded text extraction and offline PDF fixtures. The 2026-11-23–30 in-universe subset contains
  974 rows / 434 companies / 969 attachments. Historical probes resolved all 18 sampled 2020–2025
  PDFs through AttachHis after AttachLive 404; `ICICIBANK.NS` daily bars extend to 2002-07-01.
  The bounded run produced 965 saved PDFs, five no-attachment records, four oversized responses,
  947 successful text extractions and 18 no-text results. Estimated three-year PDF storage is
  143.93 GiB at the full observed mean size. Findings and ten examples are in
  [`docs/audits/2026-12-01-step-6-universe-pdfs.md`](../docs/audits/2026-12-01-step-6-universe-pdfs.md).
- Step 6B set the universe to A/B with T/Z excluded, retained active-only event filtering, and
  fetched all 24 package-accepted groups for active/suspended/delisted status. The stored week has
  2,002 in-universe rows from 1,009 companies; PDF scope retains 1,416 rows from 805 companies and
  1,401 attachments. The scoped PDF manifest has 1,398 `ok`, 15 no-attachment and three oversized
  latest statuses; extraction has 1,357 `ok`, 41 `no_text`, and three `too_large`. Fifty sample
  PDFs remain; three-year estimates are 1.30 GiB for text-only Parquet and 221.61 GiB if all scoped
  PDFs were retained. Of 70 codes absent from the active master, 60 are suspended, none delisted,
  and 10 absent from all statuses; none of those 60 has an NSE ISIN match or locally stored Yahoo
  bars. The 247-date calendar excludes 2026-01-15 and retains both Sunday special sessions.
  Findings: [`docs/audits/2026-12-01-step-6b-universe-pdfs.md`](../docs/audits/2026-12-01-step-6b-universe-pdfs.md).
- Step 5 is wired: the CLI exposes master, mapping, announcements, prices, DQ and cross-check
  commands; `make data` runs the requested ordered pipeline. The bounded 2026-11-24–30 checkpoint
  produced 705 master rows, 3,109 announcement rows over 65 pages, and 92 price rows for 20
  companies plus three configured indices. The saved DQ report has zero price flags and zero
  unresolved suspect-price events; the full calendar remains 247 dates. CI-parity check after the
  final DQ-window fix: 103 passed, 15 skipped; Ruff and strict mypy passed. GNU Make is unavailable
  on this host, so the equivalent bounded CLI pipeline was run.
- D2 and D6 are accepted in ADR-0013 and ADR-0014. D3 and D5 are settled by ADR-0015 and ADR-0007.
- Step 6C added PDF priority tiers (CLI defaults to tier 1). The March 2023 survivorship
  check found 218 of 3,483 announcement rows excluded by active-master absence, versus
  148 of 3,109 in the stored November 2026 sample. The complete comparison is in
  [known limits](../docs/known_limits.md#historical-survivorship-checkpoint), and projections
  are in the [PDF scope document](../docs/pdf_scope.md#full-range-projection).
- Step 6D bounded announcement backfills by config end, added the explicit end override
  and start-of-run date logging, and set PDF archive-first routing for filings older than
  30 days. The five-day results sample had 3,514 in-universe rows and 1,654 tier 1
  attachments. The [audit](../docs/audits/2026-12-02-step-6d-backfill-readiness.md) records
  the original projections and the isolated March 24 state repair.
- The corrected historical config ends 2026-11-30, with a 400-day price lookback and
  PDF tiers 1a, 1b and 2. See [corrected projections](../docs/audits/2026-12-02-config-correction.md).
- Step 7B implemented the approved NSE XBRL shares source, strictly prior filing
  availability, price-basis market cap, current NSE sector snapshots, and read-only
  fundamentals DQ. The ten-company check used official prior-session closes.
  Current NSE sector coverage is 1,008 of 1,009, with only BALKRISHNA unclassified.
  The [Step 7B audit](../docs/audits/2026-12-02-step-7b-market-cap-and-backfill-plan.md) records
  the bounded verification and offline backfill plan. No full historical backfill ran.
- Step 8 added a resumable six-stage runner and status reader. Stage 1 freezes all active
  A/B eligible companies with validated NSE ISIN matches. The canary is isolated and the
  optional canary gate blocks historical work if a canary stage fails. The
  [audit](../docs/audits/2026-12-02-step-8-backfill-runner.md) records the offline checks.
- Step 8B added explicit unavailable share quarters, a final retry pass, a PDF
  canary target based on available attachments, partial DQ, and measured plan rates. The
  [canary audit](../docs/audits/2026-12-02-step-8b-canary-diagnosis.md) records the evidence and limitations.
- Step 8C added final-outcome failure accounting, per-stage cooldown and resume,
  BSE transport backoff and adaptive spacing, heartbeats, and exact historical
  announcement page checks. The [audit](../docs/audits/2026-12-03-step-8c-backfill-recovery.md)
  covers 314 completed days and the 2022-11-11 partial snapshot.
- Latest complete test run: 150 passed, 15 skipped; Ruff, formatting, strict mypy and
  `git diff --check` passed.

## Next steps

1. Hand-check 20 announcements against BSE and record the audit.
2. Run the required one-month chain, then complete Phase 1 exit criteria.
3. Resume pending Phase 0 host setup: Docker checks and pre-commit hook.
4. Await the IndianAPI decision after an authenticated probe and price comparison can be run with
   `INDIANAPI_KEY` configured; do not change the default provider meanwhile.

Resolve the remaining sector lookup and reconcile Stage 2 before final Stage 6 quality checks.
See the [runbook](../docs/backfill_runbook.md).

## Blockers

- No Step 3 implementation blocker. The live announcement backfill still has a pending 2026-12-01
  day because BSE's `ROWCNT` changed during pagination; it will be retried on a later run.
- IndianAPI live validation is blocked until a valid key is provided in ignored `.env`; current
  provider assessment relies on official documentation, not observed historical responses.
- BSE returned null `INDUSTRY` values in the observed master snapshot; no values are inferred.
- Full Docker checks and pre-commit hook installation remain pending on the host.
- Full-master mapping found 2,626 securities without a validated price source; no prices have been
  downloaded for these securities.

## Open decisions

D4 was settled at 5.5% in the research worktree under ADR-0029. D1 is decided in ADR-0019. D2, D3, D5 and D6 are decided in ADR-0013,
ADR-0015, ADR-0007 and ADR-0014 respectively.

## Key numbers

Historical scores are in D:/TremorStorage/research/reports/results.csv. The frozen study excludes the newly extracted PDF bodies.
