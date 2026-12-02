# Known data and coverage limits

## Fundamentals

- The Step 7B shares table covers a bounded ten-company sample. Historical full-cohort
  coverage remains pending. The 21-day filing availability fallback is an estimate
  and is identified by `known_on_source`.
- The current NSE sector snapshot covers 1,008 of 1,009 saved in-universe companies.
  BALKRISHNA (BSE 539251) had no label. Current labels can describe earlier events,
  and using them as historical training inputs introduces look-ahead risk.
- Market cap requires shares and the preceding session's close on a verified common
  share-class and split basis. See the [Step 7B audit](audits/2026-12-02-step-7b-market-cap-and-backfill-plan.md).

## Collection and price data

- Yahoo Finance had no usable daily data for the five directly tested BSE `.BO` tickers; the
  project's saved price source is therefore based on validated NSE ISIN mappings. BSE-only
  companies without a validated NSE match have no price source. The Step 6B survivorship check did
  not request new Yahoo prices.
- For the stored week, 70 distinct announcement scrip codes were absent from the active master.
  The all-status snapshot found 60 of them as suspended securities and none as delisted; 10 were
  absent from every returned status. None of those 60 inactive codes had an NSE ISIN match or
  locally stored Yahoo bars. This is a point-in-time status/mapping observation, not evidence that
  an issuer never traded on NSE.
- BSE announcement data may contain empty or broad category/subcategory values. The configured
  PDF scope uses only labels observed in the stored-week category report and is a first-pass
  retrieval filter, not an announcement relevance classifier.
- BSE may publish announcements on non-trading days; those records are retained and mapped to the
  next trading day later. The raw dissemination time remains unchanged.
- Yahoo `Close`/`Adj Close` do not reliably reflect demerger entitlements. Unresolved
  `suspect_unadjusted` dates and all `action_related` dates are excluded from intersecting label
  windows; the source price rows are not silently rewritten.
- The announcement collector uses unofficial BSE endpoints. Response schemas and coverage may
  change; raw responses are retained to support audits and parser updates.

## Historical survivorship checkpoint

Both samples use the same December 1, 2026 all-status BSE master and saved NSE equity master.
The cohort requires an active A/B security and an NSE listing. March 13–20, 2023 was collected
for all eight dates. The stored November 23–30, 2026 checkpoint contains rows for November 24–30
and has no saved fetch for November 23. Percentages use each sample's observed totals.

| Measure | Mar 13–20, 2023 | Nov 23–30, 2026 stored sample |
| --- | ---: | ---: |
| Total announcements | 3,483 | 3,109 |
| Distinct scrip codes | 1,612 | 1,568 |
| In-universe rows | 2,255 (64.74%) | 2,002 (64.39%) |
| Rows excluded from the universe | 1,228 (35.26%) | 1,107 (35.61%) |
| Codes absent from the active master | 114 (7.07%) | 70 (4.46%) |
| Rows from codes absent from the active master | 218 (6.26%) | 148 (4.76%) |
| Absent codes found suspended (affected rows) | 56 (86 rows) | 60 (124 rows) |
| Absent codes found delisted (affected rows) | 53 (120 rows) | 0 (0 rows) |
| Codes absent across all statuses (affected rows) | 5 (12 rows) | 10 (24 rows) |
| Absent codes with unique saved NSE ISIN matches | 0 of 114 | 0 of 70 |
| Absent codes with locally saved Yahoo bars | 0 of 114 | 0 of 70 |

The current approach silently drops **35.26% of the March 2023 announcements from the derived
cohort**, including **6.26% of all rows specifically because the issuer is absent from today's
active master**. That active-master loss is 1.50 percentage points higher than in the November
sample despite similar overall exclusion. The raw and complete normalized feeds retain those
announcements. The snapshots do not establish the issuers' listing status at the time of filing.
For codes missing across every BSE status, the snapshot provides no ISIN to join. Yahoo counts
describe saved bars only because no price requests were made. See the
[Step 6C audit](audits/2026-12-02-step-6c-pdf-tiers-survivorship.md).
