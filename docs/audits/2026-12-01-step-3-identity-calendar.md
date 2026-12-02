# Audit: Step 3 ticker identity and calendar dates

- **Date:** 2026-12-01
- **Auditor:** Copilot CLI
- **Scope:** Step 3 BSE/NSE ticker map, Yahoo prices, price flags and BSE SENSEX archive
- **Commit / run_id:** Working-tree audit; raw fetch timestamps and hashes are in `data/raw/` sidecars

## Questions asked

1. Are the empty `.BO` results caused by batch or MultiIndex parsing?
2. Do the ten checkpoint companies have unambiguous NSE listings by ISIN?
3. Is `HEGAM.NS` the same issuer as BSE scrip 509631, and is there a nearby action for its extreme move?
4. What exact dates are behind price flags and the 247-versus-246 calendar differences?
5. Do the missing benchmark/stock dates exist in another collected source?

## Method

- Called `yf.Ticker("<code>.BO").history(period="1mo")` and
  `yf.download("<code>.BO", period="1mo", auto_adjust=False)` for five checkpoint scrip codes.
  Raw CSV responses and request/fetch metadata are under `data/raw/probes/yfinance_bo/`.
- Parsed the saved one-year raw Yahoo batch for all ten `.BO` tickers; counted non-null values in
  their OHLCV slices.
- Downloaded NSE's `EQUITY_L.csv` over HTTPS (HTTP 200) and saved the immutable response and
  metadata under `data/raw/master/`. The observed headers included `SYMBOL`, `NAME OF COMPANY`,
  `SERIES`, and `ISIN NUMBER` (the raw CSV has leading spaces on some headers).
- Joined the ten checkpoint BSE master rows to unique NSE records by exact ISIN; checked names
  using case/punctuation-normalized sequence similarity. Mapping output is
  [`reports/ticker_map_2026-12-01.csv`](../../reports/ticker_map_2026-12-01.csv).
- Compared exact date sets from stored stock, Yahoo-index and BSE-index Parquet files. Recomputed
  quality flags from stored prices without changing the saved trading calendar; index zero-volume
  checks are excluded.
- Checked exchange holiday/session notices linked below.

## Findings

| # | Severity | Finding | Evidence |
|---|---|---|---|
| 1 | low | Both direct `.BO` calls returned empty results for all five tested codes, each with Yahoo's `No data found, symbol may be delisted` message and no exception. The original batched response had `(ticker, field)` MultiIndex columns, but every `.BO` price slice had zero non-null cells while benchmark series had data. The parser is not the cause. | [`bo_probe.md`](../bo_probe.md); immutable raw probes and original batch sidecars |
| 2 | low | All ten companies have one unique NSE `EQUITY_L.csv` row for the exact BSE ISIN. All use `mapping_method=isin_nse`; no company is `no_price_source`. | `reports/ticker_map_2026-12-01.csv`; `data/raw/master/` |
| 3 | low | BSE scrip `509631` is `HEGAM`, `HEG Advanced Materials Limited`, ISIN `INE545A01024`. The unique NSE row for that ISIN is `HEGAM`, `HEG Advanced Materials Limited`; Yahoo reports `HEG Advanced Materials Limited` for `HEGAM.NS`. They are the same company by exact ISIN and name. | BSE master, NSE `EQUITY_L.csv`, saved `yfinance.Ticker.get_info` response |
| 4 | med | HEG's extreme close-to-close return is -62.62% on 2026-09-07. No BSE or Yahoo corporate-action row for this scrip was found within 14 calendar days of the move. Keep the price flagged for investigation; do not infer an action. | `data/interim/dq/price_flags.parquet`; price and action Parquet tables |
| 5 | med | Every company has a zero-volume row dated 2026-01-15. It is an exchange holiday for Maharashtra municipal elections, not a special trading session; these rows should not define a trading day. The DQ check and report exclude index zero-volume rows. | NSE circular [CD72233](https://nsearchives.nseindia.com/content/circulars/CD72233.pdf); [BSE 2026 holiday list](https://beta.bseindia.com/static/markets/marketinfo/listholi.aspx#!#2) |
| 6 | low | Missing-day flags are `^CRSLDX` on 2026-01-01, `532149`/BANKINDIA on 2026-11-30, and `BSE:SENSEX` on 2026-12-01. The first date exists in Yahoo `^NSEI`, `^BSESN` and the BSE archive; the second exists in all three Yahoo benchmarks and the BSE archive; the third exists in the Yahoo indices/stocks but not the BSE archive fetched before the session close. | `data/interim/dq/price_flags.parquet`; stored benchmark series |
| 7 | med | The 247-versus-246 row counts do not represent one shared extra date. All stocks have 2026-01-15, but only with zero volume; BSE SENSEX does not. BSE SENSEX instead has 2026-02-01 and 2026-11-08 special-session rows and lacks the in-progress 2026-12-01 Yahoo date. | Stored price date sets; NSE [Budget session circular](https://nsearchives.nseindia.com/content/circulars/COM72351.pdf); BSE [Muhurat notice](https://www.bseindia.com/downloads/UploadDocs/Notices/20261019-9/20261019-9.pdf) |

### HEG identity and close series

The full BSE master row is: `scrip_code=509631`, `symbol=HEGAM`,
`company_name=HEG Advanced Materials Limited`, `isin=INE545A01024`, `industry=null`,
`market_cap=10817.4`, `group=A`, `status=Active`, `snapshot_date=2026-12-01`,
`fetched_at=2026-12-01T12:12:37.648685+05:30`,
`raw_file=data/raw/bse_master/snapshot_date=2026-12-01/securities.json`. The full NSE row by that
ISIN is `SYMBOL=HEGAM`, `NAME OF COMPANY=HEG Advanced Materials Limited`, `SERIES=EQ`,
`DATE OF LISTING=10-MAY-1995`, `PAID UP VALUE=2`, `MARKET LOT=1`, `ISIN NUMBER=INE545A01024`,
`FACE VALUE=2`.

| Trading date | Close |
|---|---:|
| 2026-08-31 | 728.80 |
| 2026-09-01 | 729.90 |
| 2026-09-02 | 706.40 |
| 2026-09-03 | 707.45 |
| 2026-09-04 | 728.25 |
| 2026-09-07 | 272.20 |
| 2026-09-08 | 258.60 |
| 2026-09-09 | 262.75 |
| 2026-09-10 | 249.65 |
| 2026-09-11 | 237.20 |
| 2026-09-15 | 225.35 |

The series shows five stored trading observations before and after the flagged date. There are no
matching BSE or Yahoo action records in the 14-calendar-day check window.

### Candidate calendars (not applied)

The saved `trading_days.parquet` was **not changed**. Its current definition is the union of the
three configured Yahoo index series.

| Candidate | Dates | Difference from current Yahoo-index union |
|---|---:|---|
| Primary `^CRSLDX` only | 245 | Omits 2026-01-01, which is present in `^NSEI`, `^BSESN` and BSE SENSEX |
| Current configured Yahoo-index union | 246 | Includes 2026-01-01 and the in-progress 2026-12-01 bar |
| Intersection of the three Yahoo indices | 245 | Excludes 2026-01-01 |
| Union of all ten stock series | 247 | Adds 2026-01-15, a zero-volume holiday row |
| Intersection of all ten stock series | 246 | Adds 2026-01-15 but omits 2026-11-30, missing from BANKINDIA |
| BSE SENSEX archive | 247 | Adds special sessions 2026-02-01 and 2026-11-08; lacks 2026-12-01 |
| Union of all stock, Yahoo-index and BSE-index dates | 249 | Adds 2026-01-15, 2026-02-01 and 2026-11-08 |

The BSE archive additions are exchange sessions: 2026-02-01 was a Sunday live Budget session and
2026-11-08 was Sunday Muhurat trading. Both are absent from all three Yahoo index series. The
stock-only 2026-01-15 rows are not a session and must not be used to enlarge a calendar.

## Actions

| Finding | Action | Status | Link |
|---|---|---|---|
| `.BO` direct probes empty | Documented; ticker map now prefers the validated NSE ISIN match, retaining BSE scrip mapping only when stored BSE bars exist | Done | [`bo_probe.md`](../bo_probe.md) |
| NSE identity mapping | Rebuilt ticker map using unique ISIN matches; exact map and no-source reasons retained | Done | [`ticker_map_2026-12-01.csv`](../../reports/ticker_map_2026-12-01.csv) |
| Different date-set membership | Left the saved calendar unchanged pending owner review | Done | This report |
| HEG extreme return | Kept the quality flag and recorded no nearby observed action | Follow-up | `data/interim/dq/price_flags.parquet` |

## Verdict

Pass with follow-ups. The Yahoo `.BO` empties were provider-level empty responses, and the ten
company identities now resolve through unique ISIN matches. Calendar row counts mask different
date membership, including stale zero-volume holiday rows, exchange special sessions, and a
current in-progress bar. The calendar remains unchanged as requested; HEG's large move remains
flagged without an observed nearby corporate action.
