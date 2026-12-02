# Step 6: Universe and PDF pipeline checkpoint

- **Date:** 2026-12-01
- **Scope:** Active BSE Equity group master; announcements disseminated 2026-11-23 through
  2026-11-30; configured universe defaults (`groups: [A]`, `require_nse_listing: true`).
- **Evidence:** Master and map in the isolated Step 5 week config; immutable BSE page responses in
  `data/raw/probe/history_depth/`; PDF raw files and interim manifest/text under their configured
  zones.

## Master and announcement coverage

The installed `bse==3.3.4` package does not define security-group constants in `bse.constants`.
Its `BSE.valid_groups` tuple is the source validation list used by `listSecurities`; all 24 values
were queried with `status=Active`, `segment=Equity`. The group master contains 5,134 securities
(4,429 fetched in this run and 705 from the saved A-group snapshot). The saved week contains 3,109
announcement rows and 1,568 distinct scrip codes. Seventy distinct codes are not present in the
all-groups master.

The NSE ISIN column is the unique-ISIN map's match indicator. Shares are fractions, not percentages.
`share_of_all_announcement_rows` uses all 3,109 weekly rows as its denominator; rows with codes
outside the master do not contribute to any group.

| Group | Companies in master | Announcement rows | Share of rows | Share with NSE ISIN match |
|---|---:|---:|---:|---:|
| A | 705 | 977 | 31.42% | 99.69% |
| B | 1,973 | 1,052 | 33.84% | 97.72% |
| E | 0 | 0 | 0.00% | 0.00% |
| F | 0 | 0 | 0.00% | 0.00% |
| FC | 0 | 0 | 0.00% | 0.00% |
| GC | 0 | 0 | 0.00% | 0.00% |
| I | 0 | 0 | 0.00% | 0.00% |
| IF | 0 | 0 | 0.00% | 0.00% |
| IP | 3 | 0 | 0.00% | 0.00% |
| M | 439 | 190 | 6.11% | 0.00% |
| MS | 7 | 2 | 0.06% | 0.00% |
| MT | 122 | 44 | 1.42% | 0.00% |
| P | 55 | 3 | 0.10% | 0.00% |
| R | 7 | 0 | 0.00% | 0.00% |
| T | 159 | 89 | 2.86% | 82.02% |
| TS | 5 | 4 | 0.13% | 0.00% |
| W | 0 | 0 | 0.00% | 0.00% |
| X | 1,201 | 382 | 12.29% | 0.00% |
| XD | 0 | 0 | 0.00% | 0.00% |
| XT | 372 | 167 | 5.37% | 0.00% |
| Y | 2 | 1 | 0.03% | 0.00% |
| Z | 79 | 48 | 1.54% | 37.50% |
| ZP | 5 | 2 | 0.06% | 0.00% |
| ZY | 0 | 0 | 0.00% | 0.00% |

With the configured default universe, the separate in-universe table has 974 announcement rows
from 434 companies and 969 non-empty attachments. The full normalized announcement partitions
remain unchanged.

## PDF and history-depth outcomes

The bounded collection covered the eight inclusive calendar dates 2026-11-23 through 2026-11-30.
It processed 974 in-universe announcements: 969 had attachments and five did not. The 974 manifest
rows were 965 `ok`, five `no_attachment`, and four `too_large` (all HTTP 200 PDFs whose declared
size exceeded the configured 20,000,000-byte cap). There were no other HTTP failures. Extraction
status counts were 947 `ok`, 18 `no_text`, and four `too_large`; no OCR was attempted. The raw zone
contains 965 PDFs totaling 1,030,599,118 bytes.

The 965 downloaded PDFs average 1,067,978 bytes (1.019 MiB). Including the four oversized PDFs'
declared `Content-Length` values gives 1,164,178 bytes (1.110 MiB) across all 969 attachment
records. A linear three-year estimate scales 969 attachments across the eight-day sample to
132,753 attachments over 1,096 days, or approximately **143.93 GiB** at the full observed mean
size. This estimate assumes the sampled rate and size distribution remain representative.

Ten extracted-text examples are shown below. Seven were randomly sampled with seed 42 from the
successful non-empty extractions; three were selected to ensure genuine commercial order wins
(rather than legal/tax orders).

1. **L&T Wins (Significant*) Order for Battery Energy Storage System in Gujarat** — Larsen & Toubro
   Limited e LARSEN & TOUBRO Secretarial Department Landmark, 'A' Wing, Gr. Floor, Suren Road Off
   Andheri-Kurla Road, Chakala Andheri (East), Mumbai - 400 093, INDIA Tel: +91 022 6134 2655 Email:
   IGRC@Larsentoubro.com SEC/2026 November 25, 2026 BSE Limited National Stock Exchange of Ind
2. **Venwind Refex Power Limited, a Subsidiary of the Company, bags order for supply and project
   execution of Wind Turbine Generator including Tubular Tower for 153.7 MW** — Date: November 25,
   2026 BSE Limited National Stock Exchange of India Limited Phiroze Jeejeebhoy Towers Exchange
   Plaza, Plot No. C-1, G Block, Dalal Street, Fort, Mumbai – 400001 Bandra-Kurla Complex,
   Bandra(E), Mumbai – 400051 Scrip Code: 532884 Symbol: REFEX RE: Disclosure under Regulation 30 of th
3. **New Order Received** — Ref: RailTel/Sectt/21/SE/S-16 Date: 2 8 -Nov-2026 Sub: Intimation
   regarding major order secured. Dear Sir/Madam, Pursuant to Regulation 30 read with Part A (B) of
   Schedule III of SEBI (Listing Obligations and Disclosure Requirements) Regulations, 2015, this
   is to inform that RailTel Corporation of I
4. **Change in Senior Management Personnel of the Company** — 24 November 2026 BSE Limited, The
   National Stock Exchange of India Limited, Phiroze Jeejeebhoy Towers, Exchange Plaza, Bandra
   Kurla Complex, Dalal Street, Mumbai 400001, Bandra (East), Mumbai 400051, Maharashtra, India
   Maharashtra, India Scrip Code: 540975 Scrip Symbol: ASTERDM Dear Sir/Madam, Subje
5. **This is in continuation of our letter Ref. No: HSCL/Stock-Ex/2026-27/85 dated 24/11/2026 and
   pursuant to Regulation 30 of the SEBI (Listing Obligations and Disclosure Requirements), ....**
   — Ref. No: HSCL / Stock-Ex/2026-27/86 Date: 25/11/2026 E-mail: monika@himadri.com Ref: Listing
   Code: 500184 Ref: Listing Code: HSCL BSE Limited National Stock Exchange of India Ltd Department
   of Corporate Services Exchange Plaza, C-1, Block-G P. J. Towers, 25th Floor, Bandra Kurla Complex,
   Dalal Stree
6. **Credit Ratings by Infomeric Ratings** — 11-4s(cid:9) tilur Bank of India Fp *If(cid:9) Ref.
   No.:HO:IRC:SVM:2026-27: 297(cid:9) rd-9i-W Date: 30.11.2026 (cid:9) Scrip Code: BANKINDIA Scrip
   Code: 532149 The Vice President — Listing The Vice-President — Listing Department, Department,
   National Stock Exchange of India Ltd., BSE Ltd., Exchange
7. **Disclosure under Regulation 30 of SEBI (Listing Obligations and Disclosure Requirements),
   Regulations, 2015** — November 24, 2026 National Stock Exchange of India Limited Exchange Plaza,
   C-1 Block G Bandra Kurla Complex, Bandra (E) Mumbai – 400051, India Symbol: BHARTIARTL/ AIRTELPP
   BSE Limited Phiroze Jeejeebhoy Towers Dalal Street, Mumbai – 400001, India Scrip Code: 532454/ 890157
   Sub: Disclosure under Regu
8. **Opening of Ethos Watch Boutique at Patna, Bihar** — Ref. No.: Ethos/Secretarial/2026-27/72
   Dated: November 24, 2026 Corporate Service Department Listing Department BSE Limited National
   Stock Exchange of India Limited Phiroze Jeejeebhoy Towers, Exchange Plaza, C-1, Block G, Dalal
   Street, Bandra Kurla Complex, Bandra, Mumbai – 400001 Mumbai - 400051 Sc
9. **Intimation of Investor Presentation on standalone and consolidated financial performance of
   the Company for the quarter and half year ended on 30th September, 2026.** — FM: SEC: F-43A (XIII)
   26th November, 2026 To, To, BSE Limited National Stock Exchange of India Ltd. Phiroze Jeejeebhoy
   Towers, Exchange Plaza, 5th Floor, Plot No.C-1, G Block Dalal Street, Mumbai – 400 001. Bandra-
   Kurla Complex, Bandra (East), Mumbai 400 051. Scrip Code: 500033 NSE Symbol: FORCEMOT
10. **Bank of India has Informed the Exchange about change in MCLR** — 34-4 $4(cid:9) 4s net'
    Bank of India WWI 4( 31-411w. Ref. No.: HO: IRC:AS:2026-27:296 raliCt) Date: 27.11.2026 Scrip
    Code: BANKINDIA Scrip Code : 532149 The Vice President — Listing Department, The Vice-President
    — Listing Department, National Stock Exchange of India Ltd., BSE Ltd., Exchange Plaza,
    **[Each excerpt is the first 300 extracted characters; source encoding/OCR artifacts are preserved.]**

The independent history-depth probe is documented in
[`../history_depth_probe.md`](../history_depth_probe.md). It checked three files per date across
six historical years and found AttachLive 404 / AttachHis PDF 200 for all 18 links. Yahoo
`ICICIBANK.NS` returned daily data from 2002-07-01.

## Calendar and HEG carry-forward checks

The saved trading calendar has 247 dates. It **excludes 2026-01-15**, which the prior exchange
holiday check identified as a Maharashtra municipal-election holiday, and **includes 2026-02-01
and 2026-11-08**, the Sunday Budget and Muhurat sessions.

HEG audit conclusion: “The 2026-09-07 -62.62% price return is corporate-action-related and should
not be treated as an ordinary unexplained move. The official bhavcopy does not show an adjusted
previous close near 272, and Yahoo's `Adj Close` does not correct the demerger discontinuity. Keep
the event categorized as `action_related`; do not alter the immutable raw or saved price series.
A future return/label policy must account for the demerged entitlement before interpreting this as
investor loss.”
