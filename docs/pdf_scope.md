# Announcement PDF scope and tiers

## Current priority tiers

The CLI defaults to `--tier 1a`. The configured PDF scope is applied first. A match against
either the category or subcategory selects tier 1a or 1b, with 1a taking precedence if both
match. Tier 2 covers all other in-scope rows. `--tier all` selects all three.

**Tier 1a exact labels**

- `Award of Order / Receipt of Order`
- `Acquisition`
- `Scheme of Arrangement`
- `Restructuring`
- `Open Offer`
- `Joint Venture`
- `Diversification / Disinvestment`
- `Memorandum of Understanding /Agreements`
- `Buy back`
- `Daily Buy Back of equity shares`
- `Closure of Buy Back`
- `Public Announcement-Buyback of Shares`
- `Clarification`
- `Change in Management`
- `Change in Directorate`
- `Resignation of Director`
- `Resignation of Chief Financial Officer (CFO)`
- `Resignation of Chief Executive Officer (CEO)`
- `Raising of Funds`
- `Qualified Institutional Placement`
- `Issue of Securities`
- `Allotment of Equity Shares`
- `Allotment of Warrants`
- `Conversion of Securities`
- `Open Offer - Updates`
- `Preferential Issue`
- `Resignation of Chairman`
- `Bonds / Right issue`
- `Sub-division / Stock Split`
- `Amalgamation / Merger / Demerger`
- `Post Buyback Public Announcement`

**Tier 1b exact labels**

- `Result`
- `Results`
- `Financial Results`
- `Integrated Filing - Financial`
- `Investor Presentation`
- `Earnings Call Transcript`
- `Monthly Business Updates`
- `Outcome of Board Meeting`
- `Outcome without intimation`
- `Revision of outcome`
- `Dividend`
- `Record Date`
- `Credit Rating`
- `Interest Rates Updates`
- `Dividend Updates`

`Record Date` and `Interest Rates Updates` are in tier 1b alongside dividends and credit.
`Strikes /Lockouts / Disturbances` now falls under tier 2. The split-tier count and runtime
estimates are in the [config correction audit](audits/2026-12-02-config-correction.md).

## Evidence and recommendation

The scope is based only on category/subcategory values observed in the stored-week report:
[`category_table.md`](category_table.md). That set contains 2,002 in-universe rows (1,009
companies) from 2026-11-23 through 2026-11-30. The proposed routine exclusions match 586 rows,
leaving 1,416 rows, 805 companies, and 1,401 non-empty attachments for PDF processing.

Keep PDFs where the observed category indicates potentially material information: results,
board/meeting outcomes, securities issuance/fundraising, acquisitions and arrangements, order wins,
credit ratings, management changes, buybacks, dividends, listing events, and observed SAST
disclosures. These are represented by observed top-level categories and subcategories in the
configuration rather than by a guessed universal BSE taxonomy.

Exclude observed routine categories/subcategories: analyst/investor meetings, newspaper
publications, ESOP/ESPS allotments, trading-window closures, loss/duplicate certificate filings,
and the observed NCD interest-payment certificate. These values come directly from the stored-week
table. No category names absent from that table were added.

`Company Update` and `Others` are broad BSE categories; allowing them while excluding only the
observed routine subcategories is an intentionally broad first-pass scope, not a claim that every
included filing is price-relevant. Headlines and body text still require later relevance screening.

## Configured matching rule

`pdf.include_categories` is an allow-list of observed top-level categories. A row is then excluded
when either its normalized category **or** subcategory exactly matches an entry in
`pdf.exclude_categories` (trimmed, whitespace-collapsed, case-insensitive comparison). A row that
fails the allow-list or matches an exclusion is recorded as `skipped_by_scope` and is not fetched.
The current configured values are in `config/config.yaml` and the bounded week copy
`config/config.week.yaml`.

The collector uses `pdf.keep_pdfs: false`; after successful extraction, raw PDFs are removed except
for up to `pdf.keep_sample_n: 50` deterministic samples selected using the configured project seed.
Extraction text, hash, byte count and status remain in the interim output and manifest.

## Original tier 1 evidence (Step 6C)

The Step 6C collector used a single priority tier. Parenthetical counts below are
announcement rows from the [stored category table](category_table.md). The three `Result` rows
also carry `Financial Results`, so they count once in the projection.

| Filing type | Exact selectors and stored rows | Why prioritize it |
| --- | --- | --- |
| Orders | `Award of Order / Receipt of Order` (20) | Contract awards can change expected revenue. |
| Transactions and restructuring | `Acquisition` (49), `Scheme of Arrangement` (7), `Restructuring` (5), `Open Offer` (1), `Joint Venture` (1), `Diversification / Disinvestment` (1), `Memorandum of Understanding /Agreements` (8) | Deals can change earnings, ownership, or the scope of the issuer’s business. |
| Results and operating updates | `Result` (3), `Results` (seasonal), `Financial Results` (3), `Integrated Filing - Financial` (seasonal), `Investor Presentation` (33), `Earnings Call Transcript` (24), `Monthly Business Updates` (2) | Results and related disclosures can change earnings expectations. |
| Board decisions | `Outcome of Board Meeting` (20), `Outcome without intimation` (24), `Revision of outcome` (1) | Board outcomes disclose decisions that prior meeting notices cannot establish. |
| Buybacks and distributions | `Buy back` (1), `Daily Buy Back of equity shares` (20), `Closure of Buy Back` (1), `Public Announcement-Buyback of Shares` (1), `Dividend` (1), `Record Date` (6) | Payouts and buybacks can affect cash returns and shares outstanding. |
| Credit and clarifications | `Credit Rating` (66), `Clarification` (13), `Interest Rates Updates` (2) | Rating changes, corrections, and rate updates can alter perceived risk. |
| Leadership | `Change in Management` (63), `Change in Directorate` (13), `Resignation of Director` (9), `Resignation of Chief Financial Officer (CFO)` (2), `Resignation of Chief Executive Officer (CEO)` (2) | Leadership changes can alter expectations about execution and governance. |
| Financing and dilution | `Raising of Funds` (4), `Qualified Institutional Placement` (4), `Issue of Securities` (3), `Allotment of Equity Shares` (25), `Allotment of Warrants` (1), `Conversion of Securities` (1) | Financing terms can change leverage, share count, or dilution. |

BSE documents the off-sample `Results` submission path and the historical
`Integrated Filing - Financial` PDF filing route. The exchange discontinued that integrated PDF
route from April 1, 2025, within Tremor's configured historical range. These are
exchange-documented aliases with no stored-week feed observations.
[BSE filing circulars, pages 16 and 22](https://www.bseindia.com/markets/MarketInfo/DownloadAttach.aspx?attachedId=6b163bb8-fbe3-4e14-be9a-47b99f2cfaaf&id=20250523-40#page=22)

The March 2023 sample also supports `Dividend Updates` (payouts), `Open Offer - Updates`
(takeover terms), `Preferential Issue` and `Bonds / Right issue` (financing),
`Resignation of Chairman` (leadership), `Strikes /Lockouts / Disturbances` (operating
disruption), `Sub-division / Stock Split` (share-count change),
`Amalgamation / Merger / Demerger` (corporate restructuring), and
`Post Buyback Public Announcement` (buyback results). These selectors had zero
observations in the November sample.

## Original tier 2 observations (Step 6C)

`pdf.tier2: all_other_in_scope` is the complement of tier 1 within the allowed PDF scope.
These are the category/subcategory pairs observed in the November sample. Broad labels can
contain material filings and remain available via `--tier 2` or `--tier all`.

| Category | Observed tier 2 subcategories |
| --- | --- |
| AGM/EGM | AGM, Court Convened Meeting, EGM, Postal Ballot |
| Board Meeting | Board Meeting |
| Company Update | Amendments to Memorandum & Articles of Association, Appointment of Company Secretary / Compliance Officer, Appointment of Statutory Auditor/s, Board Meeting Cancelled, Board Meeting Rescheduled, Certificate under Reg. 74 (5) of SEBI (DP) Regulations, 2018, Cessation, Change in Corporate Office Address, Code of Conduct under SEBI (PIT) Regulations, 2015, Demise, General, Meeting Updates, Press Release / Media Release, Press Release / Media Release (Revised), Reg.24(A)-Annual Secretarial Compliance, Resignation of Company Secretary / Compliance Officer, Retirement |
| Corp. Action | Book Closure |
| Insider Trading / SAST | Disclosures under regulations 10(5), 10(6), 10(7), 18(6), 29(1), 29(2), and 31(1)/31(2). See the category table for full exchange labels. |
| New Listing | New Listing |
| Others | Intimation of Repayment of Commercial Paper (CP), Reg. 34 (1) Annual Report, Reg. 50 (1) prior intimation about a board meeting, missing subcategory |

## Full-range projection

This table records the Step 6C quiet-week baseline. The
[Step 6D audit](audits/2026-12-02-step-6d-backfill-readiness.md) adds archive-first routing
and the results-week projection.

The configured range, 2022-01-01 through 2025-10-31 inclusive, contains 1,400 calendar days.
The stored November window contains seven observed dates (November 24–30). November 23 has no
saved fetch evidence and was excluded from the rate denominator. The estimate multiplies
attachment-bearing announcement rows by 1,400 / 7 and applies the configured 1.5-second
spacing per request. Each attachment represents one planned download.

| Selection | Stored in-scope rows | Rows with attachments | Projected PDFs | One request per PDF | Two requests per PDF |
| --- | ---: | ---: | ---: | ---: | ---: |
| Tier 1 | 437 | 424 | 84,800 | 35.3 hours | 70.7 hours |
| Tier 2 | 979 | 977 | 195,400 | 81.4 hours | 162.8 hours |
| Both | 1,416 | 1,401 | 280,200 | 116.8 hours | 233.5 hours |

The two-request scenario assumes every AttachLive request requires an AttachHis fallback. All
18 sampled older attachments used that fallback. These throttle-time estimates omit retries,
transfer time beyond the request spacing, and extraction overhead. The November sample does not
measure results-season volume or historical listing changes. [History-depth probe](history_depth_probe.md)
