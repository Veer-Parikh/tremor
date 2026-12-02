# IndianAPI historical-price probe

- **Checked:** 2026-12-01
- **Decision status:** Provisional **CROSS-CHECK ONLY**; the live probe is blocked pending an API key.
- **Default provider:** Unchanged (`data.price_source: yfinance`).

## Official contract reviewed

The current [official OpenAPI document](https://dev.indianapi.in/openapi.json) specifies
`GET /historical_data`, authenticated by `X-API-Key`, with required `stock_name`, `period`, and
`filter` query parameters. The documentation example is
`stock_name=TATAMOTORS&period=1yr&filter=price`. This confirms the parameter names cited by the
third-party app; it does **not** confirm that `period` defaults to `1m`. The OpenAPI schema marks
both `period` and `filter` required. The older [Indian stock-market documentation](https://indianapi.in/documentation/indian-stock-market)
describes `period` and `filter` as optional and mentions a `5yr` default, so the implementation
follows the newer OpenAPI contract and always sends both.

The documented period values are `1m`, `6m`, `1yr`, `3yr`, `5yr`, `10yr`, and `max`. The endpoint
does not document `start`/`end` query parameters; the provider chooses a covering period and filters
the returned dates locally. `max` is available, but the documentation does not state the earliest
retained daily date or guarantee uninterrupted coverage.

The documented response contains `datasets` with `metric`, `label`, `values`, and optional
metadata. Its example has a daily `Price` series (`meta.is_weekly=false`), 50/200-day averages, and a
`Volume` series. It does not document daily open/high/low or an adjusted close. The official
documentation does not state whether the `Price` series is raw or split-adjusted.

## Pricing and limits

The official [getting-started/pricing guide](https://indianapi.in/blog/get-your-api-key-and-make-your-first-call)
lists **500 API credits** for Free, 5,000 for Hobby, 10,000 for Developer, and larger paid tiers.
It calls the quota a monthly allowance but does not publish a numeric per-minute rate limit. The
official `/usage` schema reports `total_requests`, `hard_limit`, `remaining_requests`, and
`endpoint_usage`; availability of that endpoint on the Free host is not confirmed here.

No authenticated requests were made, so there are no observed response quota headers or 429
responses to report. At this checkpoint, `INDIANAPI_KEY` was absent from both `.env` and the process
environment. Consequently, the three requested historical responses and the 30-day close comparison
could not be observed; no raw probe files were fabricated. After adding a key to ignored `.env`,
`python -m tremor.ingest.probe_indianapi` requests `period=max` for:

| Probe role | Configured ticker | Selection |
|---|---|---|
| Large cap | `RELIANCE` | Large-cap comparison |
| Small cap | `KESORAMIND` | Smallest market-cap entry in the saved BSE master snapshot (`376.19`, as returned) |
| Recently split | `INTERARCH` | Listed as ex-split on 2026-11-30 ([2026 split list](https://www.ipoguru.in/past-stock-splits/2026)) |

When run with a key, each response body is stored verbatim under `data/raw/probe/`, with a sidecar
containing fetch time, request parameters, status, relevant response headers, and SHA-256.

## Findings and recommendation

| Question | Finding |
|---|---|
| Periods and date ranges | Period choices are documented above; direct date-range parameters are not. Exact `max` retention remains unknown. |
| Daily OHLCV | The published shape provides `Price` and `Volume`; it does not document complete OHLCV. |
| Split adjustment | Not stated in the official documentation; no live before/after split comparison was possible. |
| 30-day close agreement with yfinance | Not measured because the API key is missing. |
| Free quota / rate limit | 500 credits are published for Free; a numeric requests-per-minute limit and authenticated headers/429 behavior were not observed or published in the reviewed guide. |

**Recommendation: CROSS-CHECK ONLY.** The documented response is insufficient for the project’s full
daily OHLCV contract, adjustment behavior is unspecified, and the empirical comparison is still
blocked. The provider returns null for undocumented bar fields, and the collector refuses to store
those incomplete bars as a primary price source. The active config remains `yfinance`.
