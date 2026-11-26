# Test fixtures

Tiny, hand-made, committed datasets used by unit, leakage and pipeline tests.

- Keep each fixture small (target: ~20 announcements, a few tickers, ~30 trading days).
- Never copy real scraped data here wholesale (N7); synthesize or trim heavily.
- Hand-computed expected values live next to the fixture (e.g. `labels_expected.csv`).
- Planned (Phase 1-2): `announcements_small.parquet`, `prices_small.parquet`,
  `trading_calendar.csv`, `labels_expected.csv`. Phase 7: `artifacts_small/` for Streamlit AppTest.
