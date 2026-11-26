# Data contracts

Every component reads one dataset and writes the next, so any stage can be rerun alone and
tested with a small fixture. When you change a schema: update this file, the module docstring,
the schema test, and add a changelog entry. Breaking changes need an ADR.

## Component contracts (from the spec)

| Component | Module | Takes in | Gives out | Rule it must obey |
| --- | --- | --- | --- | --- |
| Announcement collector | `ingest/announcements.py` | Date range, exchange | `announcements` | Dedupe on exchange announcement id; resumable |
| PDF parser | `ingest/pdfs.py` | PDF files | `announcement_text` | Falls back to headline when extraction fails |
| Price collector | `ingest/prices.py` | Tickers, dates | `prices_raw`, `prices_adj` | Keeps both; adjusted is used for returns |
| Company master | `ingest/master.py` | Symbols | `company_master` | Market cap = close × shares as of announcement date |
| Clean + align | `prep/clean.py`, `prep/align.py` | Raw zone | `events` with `t0` | After-close announcements get the next trading day |
| Label builder | `prep/labels.py` | `events`, prices, benchmark | `ar_1d`, `ar_5d`, `label_1d`, `label_5d` | Return base = close before `t0`; only labels look forward |
| Feature builder | `features/*` | `events`, history before `t0` | Feature matrix (one row per event) | Uses only data dated before `t0` |
| Walk-forward splitter | `validation/walkforward.py` | Dataset with dates | (train, test) index pairs | Train dates < test dates, purge + embargo gap |
| Models | `models/*` | Features, labels | Probability per event per fold | Shared `fit` / `predict_proba` |
| Calibrator | `validation/calibration.py` | Out-of-fold probabilities | Calibrated probs, reliability curve | Fitted on training folds only |
| Evaluator | `validation/metrics.py`, `explain/*` | Predictions, labels | Metrics, SHAP, ablations, error slices | Same folds for every model |
| Backtester | `backtest/*` | Calibrated probs, prices | Trade log, equity curve, net return | Costs + fixed holding period always on |
| Dashboard | `app/` | Saved artifacts only | Interactive views | No network calls, trains nothing |

## Table schemas (draft — finalise in the phase that creates each table)

### `data/raw/announcements.parquet` (Phase 1)

| Column | Type | Notes |
| --- | --- | --- |
| `id` | string | Exchange announcement id; **unique** |
| `exchange` | string | `BSE` / `NSE` |
| `scrip_code` | string | BSE code |
| `symbol` | string | NSE symbol if known |
| `ts_ist` | timestamp[tz=Asia/Kolkata] | Feed timestamp, **not null** |
| `ts_parsed_ist` | timestamp, nullable | Time parsed from the PDF/body if different |
| `category` | string | Exchange category |
| `headline` | string | |
| `pdf_url` | string, nullable | |
| `fetched_at_utc` | timestamp | Provenance |

### `data/interim/announcement_text.parquet` (Phase 1)

`id` (string, FK) · `text` (string) · `parse_status` (`ok` / `empty` / `failed` / `no_pdf`) · `n_chars` (int)

### `data/raw/prices_raw.parquet`, `prices_adj.parquet` (Phase 1)

`ticker` · `date` (date) · `open` `high` `low` `close` (float64, > 0) · `volume` (int64, ≥ 0) · `source`

### `data/raw/company_master.parquet` (Phase 1)

`scrip_code` · `nse_symbol` · `ticker` · `sector` · `shares_out` (float) · `valid_from` (date) · `valid_to` (date, nullable)

### `data/processed/events.parquet` (Phase 2)

All announcement columns + `t0` (date, first tradable day) + `ar_1d`, `ar_5d` (float) + `label_1d`, `label_5d` (int8) + `run_id`.

### `artifacts/predictions/<model>.parquet` (Phase 3+)

`event_id` · `fold` · `t0` · `horizon` · `y_true` · `y_prob` · `y_prob_calibrated` (Phase 6) · `run_id`

### `reports/results.csv` (Phase 2+, generated only)

`model` · `horizon` · `split` (`walk_forward` / `random`) · `pr_auc` · `precision_at_k` · `brier` · `n_test` · `positive_rate` · `run_id` · `git_sha`
