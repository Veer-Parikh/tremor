# Step 7B — Market cap and backfill readiness

**Date** 2026-12-02 IST. No historical full-universe backfill was executed.

## Scale check

The NSE index provides percentages, dates, and XBRL links. Absolute shares are in
the issuer-wide XBRL context. The request budget assumes one uncached index per
company and one XBRL per 2021-Q1 through 2026-Q3 quarter, for 23 quarter-ends.
Versions and off-cycle filings increase requests. Pre-listing quarters, missing
links and already verified raw cache entries reduce them.

| Cohort | Companies | Index requests | Quarterly XML requests | Total | Hours at 1.5 s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Saved announcement universe | 1,009 | 1,009 | 23,207 | 24,216 | 10.09 |
| Eligible active A/B NSE-listed master candidate scenario | 2,328 | 2,328 | 53,544 | 55,872 | 23.28 |

The currently observed cohort is from the saved November 24–30 announcement window.
The candidate scenario includes all active A/B NSE-listed master records. The historical
announcement stage can add companies, so plan a delta shares and price pass afterwards.
Excluding known pre-listing quarters reduces the saved-cohort estimate to 18,401 requests
(7.67 h) before any additional versions or off-cycle records.

## Ten-company checkpoint

Reused selected NSE index/XBRL evidence from the Step 7 probe, persisting 30 verified
filing versions for ten companies. Used actual announcement dates from saved BSE
announcements and as-traded closes from three official BSE bhavcopies. The
reported dates below are filing availability timestamps in IST. The market-cap
query never uses the same-day filing or a session before listing. The automated split
case verifies that matching raw and split-adjusted bases produce the same value.

| Symbol | Announcement date | Prior session | Close ₹ | Filing known on IST | Cap ₹ crore |
| --- | --- | --- | ---: | --- | ---: |
| ALLCARGO | 2026-11-30 | 2026-11-27 | 9.11 | 2026-10-21 16:25:51 | 1,364.48 |
| APOLLOPIPE | 2026-11-30 | 2026-11-27 | 473.55 | 2026-10-21 18:01:52 | 2,180.61 |
| HEGAM | 2026-11-30 | 2026-11-27 | 285.95 | 2026-10-15 12:20:35 | 9,430.60 |
| ICICIBANK | 2026-11-30 | 2026-11-27 | 1,595.00 | 2026-10-22 16:44:35 | 1,145,010.02 |
| RELIANCE | 2026-11-30 | 2026-11-27 | 1,380.00 | 2026-10-21 16:25:15 | 1,867,490.34 |
| TCS | 2026-11-30 | 2026-11-27 | 2,575.00 | 2026-10-19 18:37:52 | 931,657.54 |
| 5PAISA | 2026-11-25 | 2026-11-23 | 344.85 | 2026-11-13 23:31:36 | 1,687.45 |
| AARTIDRUGS | 2026-11-25 | 2026-11-23 | 482.80 | 2026-10-16 19:52:26 | 4,406.52 |
| INFY | 2026-11-25 | 2026-11-23 | 1,104.10 | 2026-10-20 12:07:37 | 448,074.32 |
| INTERARCH | 2026-11-26 | 2026-11-25 | 1,553.55 | 2026-10-12 17:35:11 | 2,612.61 |

The full-cohort DQ denominator includes 17,392 company-quarters after removing known
pre-listing quarters from the saved NSE register. The bounded sample populated 26 of
those quarters. The 17,366 missing periods measure this checkpoint's collection scope
and coverage. All ten covered companies had last-known share records aged 0–90 days
as of the historical end date.

## Current sector coverage

Checked the entire saved 1,009-company announcement cohort. The BSE bulk master had
zero populated industry labels in that cohort. NSE's Total Market constituent file
matched 458 codes by symbol and ISIN; its `Industry` column reports the NSE sector
level observed in the company quote. The remaining 551 company lookups supplied
550 more sector labels, for **1,008/1,009 (99.90%)**. All available labels use the
same NSE taxonomy and `sector_source=current_snapshot`.

**BALKRISHNA (BSE 539251)** was the only company without a label. Its NSE quote returned
no `secInfo`. The bulk file supplies a sector only, so 550 rows also have a finer industry
label from an issuer quote. The verified coverage concerns the saved cohort. The
2,328 master candidates have not all appeared in the available announcements.
[Official NSE classification](https://www.nseindia.in/static/products-services/industry-classification)
· [NSE Total Market constituent file](https://nsearchives.nseindia.com/content/indices/ind_niftytotalmarket_list.csv)

## Backfill execution plan

`python -m tremor.cli backfill plan` prints the stages, request counts, and host
dependencies using the validated config without touching raw, interim or state paths.
The price batch bound is 100 symbols from config. A Yahoo batch is a Python provider
call and can make multiple HTTP requests. Its successful historical CSV and hash
metadata can be replayed after interruption. Incremental collection continues to use
its overlapping window. The plan's per-symbol chart count is illustrative.

Market cap evaluation also needs verified as-traded or consistently split-adjusted
prices. The three sample BSE bhavcopies are independent of the Yahoo request budget.
The market-cap implementation takes the verified price basis and known corporate-action
evidence explicitly. An unverified Yahoo close is insufficient to establish that basis.

| Stage | Projected requests | Spacing hours |
| --- | ---: | ---: |
| 1. Master, all-status master, ticker map and actions | 77 | 0.03 |
| 2. Shares and sector before bulk/cache savings | 25,225 | 10.51 |
| 3. Announcements, 2022-01-01 to 2026-11-30 | 18,195 | 7.58 |
| 4. Prices, 2020-11-27 to 2026-11-30 | 11 provider batches, about 1,012 symbol chart requests | 0.42 at illustrative per-symbol spacing |
| 5. Tier 1a PDFs | 61,671 | 25.70 |
| 6. DQ report | 0 | 0 |

Stage 1 allows three duplicate default-group status requests plus the 24×3 full group/status
calls, one NSE equity master CSV and one corporate actions request. Stage 2 can use one bulk
file and 551 NSE quotes for current sectors (552 requests instead of 1,009). Stage 3 assumes
1,281 weekdays × 13 pages and 514 weekend days × 3 pages. Stage 4 assumes 1,009 mapped
issuers and three benchmarks, with 24 batches if all 2,328 eligible candidates are included.
Stage 5 uses the 30% results-heavy PDF blend and one request per attachment.

After master mapping, NSE fundamentals can overlap BSE announcements. Run the NSE shares
and sector requests through the same request budget. Yahoo prices can overlap NSE or BSE
once the required tickers are known. Run BSE PDFs after BSE announcements. Run DQ on the
saved artifacts after collectors finish.

## Verification

128 tests passed and 15 skipped. Ruff lint/format, strict mypy and `git diff --check`
passed. The offline plan and the read-only fundamentals DQ section both ran against
the actual workspace config.
