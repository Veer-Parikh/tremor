# Step 7 probe — point-in-time shares and sector

**Probe date** 2026-12-02 IST. Sampled five Group A and five Group B companies from
the saved November in-universe view. INTERARCH is both a post-2022 listing and a
recent split case. Local response examples and sampled filing XML are in
`artifacts/step6e/`. This checkpoint proposes a design for owner approval.

## Shares outstanding sources

| Source | Coverage | Depth and frequency | Point-in-time assessment |
| --- | --- | --- | --- |
| Yahoo `get_shares_full` | 10/10 returned at least one point. 8/10 returned observations before 2022-01-01. | Requested 2000-01-01 to 2026-12-02. Observed median gaps between count changes were one to four calendar days across the nine multi-point series, after dropping conflicting dates. | The endpoint supplied observation dates and counts, without original publication timestamps or historical revisions. No guarantee that a historical value was known on its observation date. |
| Yahoo `Ticker.info` | 10/10 had `sharesOutstanding` and `marketCap`. | One current snapshot. No historical parameter or measured update schedule. | Useful to compare current totals, and as a diagnostic rollback anchor. Applying it to a past date would leak. |
| BSE `equityMetaInfo` / `listSecurities` | Metadata and `Mktcap` 10/10. Direct shares 0/10. | Current metadata includes `FaceVal`, and `PAIDUP_VALUE` was blank for all ten. `Mktcap` in the saved December 1 master was populated. No dated history returned by either endpoint. | A market-cap snapshot or face value alone cannot reconstruct a historical count. |
| NSE shareholding index + XBRL | 10/10 filing indexes and 10/10 with a parsed sampled XBRL total. | Quarterly plus occasional off-cycle filings. Nine names have all 19 quarter-end index dates from Mar 2022 through Sep 2026. INTERARCH has all nine quarter-ends since listing. Old indexes may link to missing XML. | Use original broadcast or revision timestamps for availability. A quarter-end alone is insufficient. |
| BSE shareholding index | 0/10 usable HTTP responses in this probe. | BSE offers a shareholding portal. Its tested JSON route returned 403 for all ten with and without the documented query fields. No quarter depth was measured. | Potential alternate filing source once the original signed record and publication date are verified. |
| BSE `actions` + Yahoo current count | 10/10 returned action rows and a current anchor. Four had an identifiable split or bonus in the sampled period. | Queried only the ten scrips from 2022-01-01 to 2026-12-02. Uses `Ex_date` and `Purpose`, with rates extracted manually from observed action text for the comparison. | Event-driven. A rollback uses a future anchor and future actions, so it is a diagnostic only. |

The installed `bse` package exposes `equityMetaInfo`, `listSecurities` and `actions`.
The exchange endpoint used by the NSE shareholding method was queried directly so the
raw response could be inspected. It returned the index fields `date`,
`submissionDate`, `broadcastDate`, `revisionDate`, `recordId` and `xbrl`.
Percentage fields in the index do not establish the absolute share count.
[NSE shareholding portal](https://www.nseindia.com/companies-listing/corporate-filings-shareholding-pattern)
· [SEBI exchange filing links](https://www.sebi.gov.in/curation/corporate_filings.html)

| Company | BSE code / group | First Yahoo shares date | Yahoo rows / distinct counts | Earliest NSE index date | Indexed quarters since 2022 |
| --- | --- | --- | ---: | --- | ---: |
| HEGAM | 509631 / A | 2026-09-23 | 1 / 1 | 2015-12-31 | 19 |
| RELIANCE | 500325 / A | 2015-11-25 | 701 / 297 | 2015-12-31 | 19 |
| ICICIBANK | 532174 / A | 2015-12-10 | 1,491 / 975 | 2015-12-31 | 19 |
| TCS | 532540 / A | 2015-10-12 | 773 / 271 | 2015-12-31 | 19 |
| INFY | 500209 / A | 2008-07-18 | 886 / 395 | 2015-12-31 | 19 |
| INTERARCH | 544232 / B | 2024-08-27 | 260 / 88 | 2024-08-23 | 9 |
| AARTIDRUGS | 524348 / B | 2017-04-29 | 1,618 / 1,113 | 2015-12-31 | 19 |
| APOLLOPIPE | 531761 / B | 2019-11-15 | 1,354 / 941 | 2019-11-08 | 19 |
| ALLCARGO | 532749 / B | 2017-04-29 | 1,652 / 969 | 2016-01-01 | 19 |
| 5PAISA | 540776 / B | 2018-10-29 | 1,566 / 1,187 | 2017-11-15 | 19 |

Nine issuers had an index record broadcast before 2022-01-01, and a pre-2022 XML total
was verified for each. For example, 5PAISA's 2021-09-30 index row shows a January 2022
broadcast and a placeholder XML URL. The June 2021 XML was retrievable, with a September
2021 index broadcast. The 19-quarter checks refer to index dates. This probe retrieved
selected XML filings per company and did not verify every quarterly attachment.

Nine Yahoo histories had same-date conflicting counts, from 67 dates for INTERARCH to 205
for ICICIBANK. HEGAM returned a single observation. RELIANCE's last observation was January
23, 2026, and AARTIDRUGS, ALLCARGO and TCS stopped in April 2026. Frequent changes in the
returned series and gaps at the end limit its use even as a comparison source.

INTERARCH listed on 2024-08-26. Its first index record is as of 2024-08-23, lists
submission on 2024-08-26 and broadcast on 2024-09-30, and contains 16,640,431 shares.
It has no 2022 record. Yahoo first returns shares on 2024-08-27. A conservative
filing-only feature would be missing up to the first usable publication and the first
prior-session close, even after listing.
[BSE annual report confirming listing date](https://www.bseindia.com/xml-data/corpfiling/AttachLive/b97ea9db-9327-4bb4-9a54-8aa20c2ad822.pdf#page=100)

### Field and corporate-action checks

Observed XBRL totals use `NumberOfShares` in the issuer-level `ShareholdingPatternI` or
`ShareholdingPattern_ContextI` context. Verify context, date, identifier and units,
and reconcile the total against fully paid shares, partly paid shares and shares
underlying depositary receipts. For ICICIBANK in Mar 2022 the total was 6,948,771,375,
including 1,318,553,693 underlying depositary-receipt shares already included in the
total. Counting only the 5,630,217,682 fully paid field would understate the issuer
total. RELIANCE also reported 1,064,705 partly paid shares that quarter. They may
require a separate price basis from the main equity line. Flag unresolved share
classes rather than multiplying the entire total by the primary ticker's close.

For rollback, divide the current count by the product of each intervening split
factor (old face value / new face value) and bonus factor (1 + new / old).

| Example | Factor | Rollback from current Yahoo anchor | Comparison filing |
| --- | ---: | ---: | ---: |
| INTERARCH, before 2026-11-30 split | 5 | 84,085,160 / 5 = 16,817,032 | 16,817,032 in Sep 2026 |
| HEGAM, before 2024-10-18 split | 5 | 329,798,912 / 5 = 65,959,782.4 | 38,595,506 in Mar 2022 |
| RELIANCE, before 2024-10-28 bonus | 2 | 13,532,472,634 / 2 = 6,766,236,317 | 6,765,994,014 in Mar 2022 |
| ALLCARGO, before 2024-01-02 bonus | 4 | 1,497,778,469 / 4 = 374,444,617.25 | 245,695,524 in Mar 2022 |

Rollback ignores buybacks, rights and preferential issues, ESOP allotments,
mergers, and demergers. The probe found buybacks for TCS, INFY and AARTIDRUGS, a
rights issue for 5PAISA, and spin-offs for HEGAM, RELIANCE and ALLCARGO. No-action
rollback is still an assumption, since the action response need not capture every
change in outstanding shares. HEGAM and ALLCARGO show why a complete ratio calculation
can still yield invalid historical shares.

## Sector sources

| Source | Coverage | Observed fields and history |
| --- | --- | --- |
| BSE `equityMetaInfo` | 10/10 sector and industry | `Sector`, `IndustryNew`, `IGroup`, `Industry` / `ISubGroup`. Current taxonomy reply. No as-of argument or verified history to 2022. The BSE master `INDUSTRY` was null for all ten. |
| NSE company quote | 10/10 via `NextApi/apiClient/GetQuoteApi` | Observed `equityResponse[0].secInfo.sector`, `industryInfo`, `basicIndustry`, and `listingDate`. The legacy quote and metadata routes did not supply sector values. The working response is current-only. |
| Yahoo `Ticker.info` | 10/10 sector and industry | `sector` and `industry`. Current-only, with no as-of argument. |

NSE's `basicIndustry` matches BSE's `Industry` for all ten. Sector levels differ.
For HEGAM, BSE returns Industrials and NSE returns Capital Goods. For ALLCARGO,
BSE and NSE return Services, while Yahoo returns Industrials. INTERARCH has current
labels in all three sources and none of these endpoints supplies a 2022 sector record.
Snapshot update cadence and historical reclassifications were not observable.

## Recommendation for approval

1. **Primary shares source:** NSE issuer-level quarterly XBRL filings matched through the
   validated issuer identity and the ISIN valid at filing time. Resolve ISIN changes
   using exchange evidence rather than forcing the latest identifier onto older filings.
   Store both share date and public availability timestamp, retain versions,
   and consider only filings and revisions already observable at the event cutoff. If the
   original XML was replaced, use the revision only from its verified release time.
2. **Fallback shares source:** An earlier verified exchange/issuer filing for the same
   share class, carried forward and adjusted for split or bonus factors already public
   and effective by the cutoff. Use an archived BSE or issuer filing only after verifying
   its value and publication time. Mark stale or unresolved capital-change cases missing.
   Track `shares_source` as `filing` or `filing_carried_forward` in the model. Preserve
   `rolled_back` and `current_snapshot` only for diagnostics. A Yahoo history value with
   an unverified availability date is also diagnostic.
3. **Sector:** Use BSE metadata for a dated snapshot, preserving taxonomy levels and
   source. Use NSE's basic industry to cross-check the mapping. Historical training should use only
   snapshots demonstrably available by the cutoff. Use missing otherwise. Current
   classifications can be used for descriptive slices if marked as current snapshots.
4. **Market cap:** `market_cap_pit(code, date) = shares_at(date) × close(prior trading day)`.
   For the date-only contract, choose observations with verified public availability
   strictly before the start of that IST date. Use the immediately preceding official
   trading session, return missing for a missing bar, and require price and share counts
   on the same split and share-class basis. When a split is effective on the event date,
   convert the previous close to the new share basis only using an already-known factor.
   When provider history has already been restated to a later split basis, use a verified
   as-traded close or return missing. Dividend-adjusted close is unsuitable for market cap.

The subsequent Step 7B approval selected the verified filing fallback and allowed
current labels from one taxonomy. See [ADR-0020](decisions/0020-known-on-shares-and-nse-sector.md)
and the [implementation audit](audits/2026-12-02-step-7b-market-cap-and-backfill-plan.md).
