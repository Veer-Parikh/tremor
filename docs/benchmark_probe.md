# Benchmark source probe

**Checked:** 2026-12-01  
**Window:** 2025-12-01 through 2026-12-01 inclusive

## Yahoo Finance

The configured yfinance downloader returned daily observations for all three requested index
tickers with `auto_adjust=False` and actions enabled:

| Ticker | Rows stored |
| --- | ---: |
| `^CRSLDX` (Nifty 500) | 245 |
| `^NSEI` (Nifty 50) | 246 |
| `^BSESN` (BSE Sensex) | 246 |

Yahoo's end parameter is exclusive; the request used `2026-12-02` to cover the configured inclusive
end date. A `2026-12-01` daily row was present in the Yahoo response fetched around 12:13 IST, while
the Indian market was still open; it is excluded from the final trading calendar.

## BSE comparison

`fetchIndexNames()` returned the observed index-name fields `Indx_cd` and `shortalias`; `SENSEX`
matched a valid BSE index code. `fetchHistoricalIndexData()` returned a CSV with
`Date,Open,High,Low,Close`. The one-year comparison collector parsed and stored 247 rows for
`BSE:SENSEX`, dated 2025-12-01 through 2026-11-30. Its immutable source CSV is under
`data/raw/bse_index/index=SENSEX/from=2025-12-01/to=2026-12-01/`. The archive contains the
2026-02-01 Budget session and 2026-11-08 Muhurat session; it does not contain a 2026-12-01 bar
because the fetch preceded that session's close.

## Calendar coverage and configured benchmark

The current calendar is the 247-date union of BSE SENSEX archive dates and `^NSEI` dates, excluding
the incomplete 2026-12-01 session. It runs from 2025-12-01 through 2026-11-30 and includes the
official BSE special sessions on 2026-02-01 and 2026-11-08. `^NSEI` and `^BSESN` lack both Sunday
sessions. `^CRSLDX` additionally lacks 2026-01-01, which is present in `^NSEI` and the BSE archive.

Per ADR-0015, `^NSEI` is the configured primary benchmark until `^CRSLDX` has an observation for
every official calendar date. `^CRSLDX` remains collected as a secondary series. Raw response
artifacts are local and must not be redistributed.
