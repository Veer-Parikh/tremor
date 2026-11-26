# Phase 1: Data gathering

| Field | Value |
| --- | --- |
| Status | Not started |
| Effort | Week 1, about 3 days |
| Requirements | F1, F2, F3, F4, N3, N4, N7 |
| Depends on | Phase 0 exit criteria |
| Source | `docs/spec/tremor-spec.md` §Phase 1 |

## Goal

The raw zone holds announcements, PDFs, prices (raw + adjusted) and a point-in-time company master for the full range.

## Build (task list — tick as you go)

- [ ] Settle open decisions D1, D2, D5, D6 (ADRs)
- [ ] BSE announcement collector (`ingest/announcements.py`), extend the existing notices scraper
- [ ] PDF downloader + parser with headline fallback (`ingest/pdfs.py`)
- [ ] Price collector for stocks + benchmark, raw and adjusted (`ingest/prices.py`)
- [ ] Company master: BSE code, NSE symbol, ticker, sector, shares outstanding by date (`ingest/master.py`)
- [ ] Shared HTTP session: delay, retries (tenacity), identifiable User-Agent, on-disk cache
- [ ] Wire into `pipeline/data.py`
- [ ] Run the whole chain on **one month** of data first, then scale

## Files to create / touch

- `src/tremor/ingest/*`
- `src/tremor/pipeline/data.py`
- `tests/unit/test_data.py`
- `tests/fixtures/`

## Tests (write first, watch fail, then implement)

- [ ] Schema test on every table
- [ ] Duplicate-id test
- [ ] Hand-check 20 announcements against the exchange site (record in an audit)
- [ ] Prices: no negative values; a known split is adjusted correctly
- [ ] Rerun fetches nothing new (N3)

## Exit criteria (done when)

Raw zone holds announcements, PDFs and prices for the full range, and a rerun fetches nothing new.

Also required: `make check` green; changelog entry; `memory/CURRENT_STATE.md` updated.

## Risks and mitigations

- NSE throttling → BSE only (ADR-0007)
- yfinance gaps → validate a sample against bhavcopy; keep raw + adjusted
- Inconsistent timestamps → store feed time and parsed time

## Notes / handoff log

_Append dated notes here while the phase is active (decisions in progress, gotchas, partial results)._
