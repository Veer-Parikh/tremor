# Audit: Step 3B price data and calendar

- **Date:** 2026-12-01
- **Auditor:** Copilot CLI
- **Scope:** HEG price-event diagnosis, calendar, price-quality safeguards, bhavcopy validation and
  full active BSE master coverage
- **Commit / run_id:** Working-tree audit; cross-check report `reports/prices_crosscheck_20261201T131229+0530.md`

## Questions asked

1. Does the HEG 2026-09-07 -62.62% return have a BSE announcement and exchange-price explanation?
2. Are current-day/incomplete, weekend, and IST whole-day announcement safeguards implemented?
3. Which dates define the official trading calendar, and what should happen to off-calendar
   zero-volume and missing bars?
4. How closely do Yahoo closes match BSE bhavcopy for a 10-ticker/30-session sample?
5. What fraction of the full active BSE security master maps to NSE by ISIN?

## Method

- Ran `.\infra\scripts\tremor.ps1 check`.
- Recomputed full-master mapping with the saved 2026-12-01 BSE `group=ALL`, `status=Active`,
  `segment=Equity` response and saved NSE `EQUITY_L.csv`; used `persist=False` so the operational
  ten-company ticker map was not replaced.
- Read the rebuilt calendar, DQ outputs, and immutable bhavcopies.
- Ran `python -m tremor.cli prices crosscheck --sample 10 --days 30 --secondary bse_bhavcopy`.
- See the focused HEG filing and price comparison in
  [`hegam_2026-09-07.md`](hegam_2026-09-07.md).

## Findings

| # | Severity | Finding | Evidence |
|---|---|---|---|
| 1 | low | Step 2 safeguards are all done: today's/future days remain pending, today's day is not completed before 21:30 IST, configured weekends are included, and a single-day request spans 00:00:00–23:59:59 IST. | `announcements.py::_can_mark_complete`; `test_backfill_keeps_today_pending_until_2130_then_refetches`, `test_backfill_includes_weekends_when_configured`, `test_page_uses_full_ist_calendar_day` |
| 2 | medium | HEG 509631's 2026-09-07 return is associated with the announced composite scheme and record date. BSE's previous close is 729.05 and close 274.05; Yahoo `Close` and `Adj Close` are both 272.20. The prior close is not reset near 272, so bhavcopy alone does not provide an adjusted total-return reference. | [`hegam_2026-09-07.md`](hegam_2026-09-07.md); saved BSE announcement and bhavcopy |
| 3 | low | Calendar contains 247 dates, 2025-12-01 through 2026-11-30, from the official BSE index archive unioned with `^NSEI`; the in-progress 2026-12-01 session is excluded. It retains special Sunday sessions 2026-02-01 and 2026-11-08. | `data/interim/calendar/trading_days.parquet`; benchmark source files |
| 4 | low | NSE's 2026-01-15 trading holiday for Maharashtra municipal elections is outside the calendar. Ten stock zero-volume rows on that date were removed from clean prices and individually recorded; index series are not subject to the zero-volume rule. | `data/interim/dq/dropped_price_rows.parquet`; NSE circular [CD72233](https://nsearchives.nseindia.com/content/circulars/CD72233.pdf) |
| 5 | medium | Yahoo returned no `BANKINDIA.NS` bar on 2026-11-30. BSE bhavcopy has previous close 162.75, close 163.60, volume 371,451. The bar is recorded as a provider gap; it is not forward-filled. | `data/interim/dq/missing_price_bars.parquet`; saved 2026-11-30 BSE bhavcopy |
| 6 | medium | For the 10 ticker sample across 30 recent trading sessions, 289 close pairs were compared. Median absolute difference is 0.083802%; 95th percentile is 0.417263%; scrips 500547, 523642 and 532174 exceeded the configured 1% tolerance on at least one date. | [`reports/prices_crosscheck_20261201T131229+0530.md`](../../reports/prices_crosscheck_20261201T131229+0530.md) and its details CSV |
| 7 | medium | Among all 5,134 active BSE securities, 2,508 mapped by unique ISIN to NSE. The 2,626 without a usable source are 51.1492%: 2,625 have no BSE-ISIN match in the NSE equity master, and one lacks an ISIN and has no matching NSE symbol. The coverage run did not download prices or replace the saved ticker map. | Saved full BSE master and NSE `EQUITY_L.csv`; `ticker_mapping.build_ticker_map(..., persist=False)` |
| 8 | low | `^NSEI` is the configured primary benchmark pending complete `^CRSLDX` coverage. Against the 247-date official calendar, `^CRSLDX` lacks 2026-01-01 and the two special Sundays; `^NSEI` and `^BSESN` lack the two special Sundays. | `config/config.yaml`; ADR-0015; saved index series |
| 9 | low | Extreme close moves without a nearby action are recorded as `suspect_unadjusted`; unresolved suspect dates invalidate intersecting required event windows. Current HEG row is `action_related`, not `suspect_unadjusted`. | `data/interim/dq/price_event_flags.parquet`; `tests/unit/test_label_price_safety.py` |

## Quality and verification

`.\infra\scripts\tremor.ps1 check` completed successfully: **91 passed, 15 skipped**. Ruff and
strict mypy both passed. The calendar contains 247 dates. `price_event_flags.parquet` contains one
HEG `action_related` row (`-0.626227`, nearby action present); the missing-bars output contains the
BANKINDIA 2026-11-30 gap. The BSE cross-check has 289 comparisons out of the requested maximum 300
because provider/date coverage is not complete.

## Actions

| Finding | Action | Status |
|---|---|---|
| HEG ex-date return | Keep price series unchanged; document event and restrict suspect flags to unexplained moves | Done |
| Calendar membership | Persist BSE archive + `^NSEI` union and exclude the incomplete current session | Done |
| Zero-volume off-calendar rows | Drop from clean price table only after writing explicit DQ records | Done |
| Missing stock bar | Record the source gap; never forward-fill | Done |
| `^CRSLDX` gaps | Set `^NSEI` primary until the Nifty 500 covers every official date (ADR-0015) | Done |
| Full-master price coverage | Report `none` mappings and reasons; do not download prices | Done |

## Verdict

Pass for the requested Step 3B checkpoint. Price gaps and exclusions remain auditable, special
sessions are preserved, and missing bars do not become synthetic observations. The Yahoo/BSE
comparison is strong in aggregate but has three over-tolerance scrips for date-level follow-up.
The Step 3B work is complete; no Step 5 work was started.
