# Yahoo `.BO` ticker probe

**Checked:** 2026-12-01 around 12:26 IST  
**Requests:** `yf.Ticker("<code>.BO").history(period="1mo")` and
`yf.download("<code>.BO", period="1mo", auto_adjust=False)` (progress disabled).

| BSE scrip code | `Ticker.history` | `download` | Returned message |
|---|---|---|---|
| 500547 | Empty, 0 rows | Empty, 0 rows | `No data found, symbol may be delisted` |
| 500850 | Empty, 0 rows | Empty, 0 rows | `No data found, symbol may be delisted` |
| 509631 | Empty, 0 rows | Empty, 0 rows | `No data found, symbol may be delisted` |
| 512455 | Empty, 0 rows | Empty, 0 rows | `No data found, symbol may be delisted` |
| 523642 | Empty, 0 rows | Empty, 0 rows | `No data found, symbol may be delisted` |

Neither method raised an exception for these requests. Each call emitted the message shown above.
The response frames and request/fetch metadata were preserved under
`data/raw/probes/yfinance_bo/`; the JSON sidecars contain the exact fetch timestamps.

## Parsing diagnosis

The empty results are not caused by our batch/MultiIndex parser. The two direct, single-ticker
methods independently returned zero rows for each tested `.BO` symbol. In addition, the saved
one-year batch response has MultiIndex `(ticker, field)` columns for the `.BO` tickers, but each
`.BO` slice has zero non-null price cells. The batch also contains populated benchmark values, so
the batch is not globally empty. Our parser can locate tickers in either MultiIndex level; with no
`.BO` price cells, it correctly returns no prices and proceeds to the configured NSE fallback.

This confirms Yahoo supplied no `.BO` bars for the five tested scrip-code symbols during the probe
period; it does not establish whether Yahoo uses another BSE-specific symbol convention. No ticker
mapping logic was changed as part of this probe.
