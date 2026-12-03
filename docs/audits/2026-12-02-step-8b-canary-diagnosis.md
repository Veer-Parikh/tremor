# Step 8B canary diagnosis

**2026-12-02 IST.** Evidence comes from the saved canary progress, stage logs, exchange response cache, equity listing master and interim Parquet files. The canary and historical backfill were not started. Live requests made during this investigation were zero.

## Stage 2 shares and sectors

The shares and sector collection returned after 599.23 seconds and failed its acceptance check. The runner had no per-stage cap. Its deadline, when requested with `--max-hours`, applies to the run. The old progress calculation subtracted 398 observed requests from a 501-request planning allowance, leaving an estimated 103. That estimate was not a queue of 103 abandoned requests. State recorded 19 companies complete and one failed.

1. **GOKUL (BSE 532980), quarter ended 2021-12-31.** The old state records HTTP 404 for the filing URL listed by NSE. The response establishes that the file was unavailable at the listed archive URL when requested. It does not establish why NSE returned 404. [NSE filing URL](https://nsearchives.nseindia.in/corporate/xbrl/SHP_163858_580413_10012022011005_WEB.xml)
2. **DHATRE, quarter ended 2026-09-30.** The saved NSE index returned an empty array, leaving no filing URL or share rows. This was the other stage data error. Its sector row was present.

The quarter audit also found a previously uncounted gap for **POWERINDIA**, 2021-06-30. The NSE index supplied an archive URL ending in `/xbrl/-`, a placeholder the collector did not fetch. The 20 sector rows all had labels. The 362 share rows include filings outside the distinct expected-quarter count below.

### Quarterly coverage reconstructed from cache

Expected quarters start at the first completed quarter end on or after the NSE listing date and the configured 2021-Q1 start, up to the pinned 2026-12-02 snapshot. The unavailable column shows how the new collector classifies the observed gaps on resume. The original saved data remains intact.

| NSE symbol | Expected | Fetched | Unavailable on resume |
| --- | ---: | ---: | ---: |
| ESTER | 23 | 23 | 0 |
| INTLCONV | 21 | 21 | 0 |
| VSTIND | 23 | 23 | 0 |
| TPLPLASTEH | 23 | 23 | 0 |
| UNIONBANK | 23 | 23 | 0 |
| INDOCO | 23 | 23 | 0 |
| ALPA | 23 | 23 | 0 |
| GOKUL | 23 | 22 | 1 |
| JSWENERGY | 23 | 23 | 0 |
| TREEHOUSE | 23 | 23 | 0 |
| DHATRE | 1 | 0 | 1 |
| HDFCAMC | 23 | 23 | 0 |
| AEPL | 3 | 3 | 0 |
| POWERINDIA | 23 | 22 | 1 |
| EXXARO | 21 | 21 | 0 |
| SENCO | 13 | 13 | 0 |
| YATRA | 13 | 13 | 0 |
| SURAKSHA | 8 | 8 | 0 |
| CHEMBONDCH | 5 | 5 | 0 |
| PINELABS | 4 | 4 | 0 |
| **Total** | **342** | **339** | **3** |

## Stage 3 announcements

The saved log records a transport failure followed by one retry. On 2022-01-11, cached page 12 arrived immediately before the failure and successful page 13 arrived immediately after the retry began. This identifies page 13 as the likely failed request. The old log did not retain the failed URL. The day subsequently completed with all 31 pages and all 1,513 rows advertised by the feed. All 12 calendar days in the window are marked complete, with no pending or failed days. The request failure remains visible in the cumulative counter.

## Stage 5 PDFs and stage 6 DQ

The canary had 162 eligible tier 1a attachments in the window, making the target 162. All 162 downloads were served by AttachHis. Extraction returned 158 `ok`, four `no_text`, and zero each for `too_large`, `not_pdf` and `http_error`. The original 38-item deficit came from comparing against 200. The new default terminal-error threshold is 2%, and unresolved transport/API failures are retried and block a pass. The original run never reached DQ. After this change the canary always attempts DQ, with partial status if a prerequisite stage did not pass.

## Measured plan

| Stage | Estimated requests or workload | Hours |
| --- | --- | ---: |
| Master and ticker mapping | 77 requests | 0.03 |
| Shares and sectors | 58,201 requests | 24.34 |
| Announcements, low / 30% results blend / high | 24,600 / 27,290 / 33,567 requests | 10.95 / 12.15 / 14.95 |
| Prices | 2,331 symbols in 24 provider batches, about 4,574 HTTP calls | 2.05 |
| Tier 1a PDFs | 61,671 attachments | 37.69 |
| DQ | Local reads | 0 network hours |

Stage 2 uses 599.23 seconds / 398 observed requests. Stage 3 uses 418.34 seconds / 261 pages and assumes 18 to 25 pages per weekday plus three per weekend day. Stage 4 uses 167.64 seconds / 53 symbols. Stage 5 uses 2.2 seconds per attachment, before extra archive fallback requests. With stages 2, 3 and 4 in parallel, the low, blended and high wall-clock estimates are 48.67, 49.87 and 52.67 hours when PDFs start after stage 3. The hypothetical streaming estimate is 37.72 hours under a steady PDF feed. Streaming is outside the implemented runner.

The original canary progress hash matches the legacy config signature. On the next invocation the runner will migrate that signature in place, retain stages 1, 3 and 4 as complete, and resume stages 2 and 5 using their caches before DQ.

## Offline verification

142 tests passed and 15 were skipped with coverage reporting. Ruff lint and formatting, strict mypy, and the Git diff whitespace check passed. The suite tested terminal filing persistence, PDF availability and transient failure handling, final retry and partial DQ, and migration of the old canary progress format. The live rerun remains pending.
