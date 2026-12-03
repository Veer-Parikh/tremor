# Data contracts

Every component reads one dataset and writes the next, so any stage can be rerun alone and
tested with a small fixture. When you change a schema: update this file, the module docstring,
the schema test, and add a changelog entry. Breaking changes need an ADR.

## Component contracts (from the spec)

| Component | Module | Takes in | Gives out | Rule it must obey |
| --- | --- | --- | --- | --- |
| Announcement collector | `ingest/announcements.py` | Date range, exchange | `announcements` | Dedupe on exchange announcement id; resumable |
| PDF parser | `ingest/pdfs.py` | In-universe announcements and BSE PDF URLs | PDF manifest and `announcement_text` | Serial, hash-checked download; no OCR or raw overwrite |
| Price collector | `ingest/prices.py`, `ingest/providers/*` | Configured source, tickers, dates | Daily prices, ticker map, actions, benchmark calendar, DQ flags | Provider interface returns standard daily bars; never drops flagged rows |
| Company master | `ingest/master.py` | BSE security master and actions | Dated securities snapshots and corporate actions | Preserve observed BSE values; do not infer missing fields |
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

### Shares outstanding and sector snapshots

`data/interim/shares_outstanding/part.parquet` contains BSE scrip and NSE symbol, filing
`quarter_end` (reported effective date, including off-cycle filings), `known_on` (IST),
`known_on_source`, verified `shares`, `shares_source`, `source`, `filing_id` and
`fetched_at`. `status` is `fetched` or `unavailable`. An unavailable quarter has a
recorded reason, the filing URL when NSE supplies one, and null shares and `known_on`.
For fetched records, `known_on` uses the latest supplied publication/revision timestamp, or the
reported period date plus 21 days when timestamp fields are absent. The collector saves
the index and versioned XBRL bytes under `data/raw/shares_outstanding/nse/` and resumes
from a company watermark keyed by snapshot and start date.

`data/interim/sector/part.parquet` contains BSE scrip, NSE symbol, sector, industry,
source, `sector_source=current_snapshot`, and `snapshot_date`. The lookup uses the most
recent available NSE label if there is no dated classification for the requested date.
Current snapshots used for past dates carry a look-ahead risk and must not be promoted
to a verified point-in-time training feature. Raw quote and index
classification responses are under `data/raw/sector/nse/`.

The market-cap query uses only filings strictly before IST midnight on the event date
and the immediately preceding session's verified raw or split-adjusted close. A
split-adjusted close requires a corresponding share conversion factor.

### Raw BSE announcement pages (Phase 1)

Each request is a single day and is saved as
`data/raw/bse_announcements/date=YYYY-MM-DD/page_NNNN.json`. The JSON envelope records `fetched_at`
in `Asia/Kolkata`, request parameters and the unchanged BSE response under `response`. Re-fetches
with changed content are written as immutable `revisions/fetched_at=.../page_NNNN.json` files.

### `data/interim/announcements/month=YYYY-MM/part.parquet` (Phase 1)

| Column | Type | Notes |
| --- | --- | --- |
| `ann_id` | string | `NEWSID`; SHA-256 fallback; unique, earliest dissemination retained |
| `scrip_code` | integer, nullable | `SCRIP_CD` |
| `security_name` | string, nullable | `SLONGNAME` |
| `category` | string, nullable | `CATEGORYNAME` |
| `subcategory` | string, nullable | `SUBCATNAME` |
| `headline` | string, nullable | `HEADLINE` |
| `news_time_ist` | timestamp[tz=Asia/Kolkata] | `DT_TM`, interpreted as IST |
| `dissemination_time_ist` | timestamp[tz=Asia/Kolkata] | `DissemDT`, public time, interpreted as IST |
| `attachment_name` | string, nullable | `ATTACHMENTNAME` |
| `pdf_url` | string, nullable | BSE AttachLive URL built from `ATTACHMENTNAME` |
| `segment` | string | Requested BSE segment (`equity`) |
| `fetched_at` | timestamp[tz=Asia/Kolkata] | Raw page fetch time |
| `raw_file` | string | Relative path to the exact raw page used |

### In-universe announcements and PDFs (Phase 1)

`universe.groups` defaults to `[A, B]`, `universe.exclude_groups` defaults to `[T, Z]`, and
`universe.require_nse_listing` defaults to `true`. These
settings filter only `data/interim/announcements/in_universe.parquet`; raw pages and the complete
monthly normalized announcement partitions remain unchanged. The separate view joins BSE scrip
codes to their latest **active** master group and, when required, to a non-empty observed NSE symbol.

`pdf.include_categories` is an allow-list of observed top-level BSE categories. Values in
`pdf.exclude_categories` are matched against either category or subcategory, allowing routine
subcategories under a broad category to be excluded. Out-of-scope rows receive a
`skipped_by_scope` manifest row and are not fetched. For remaining rows, either category or
subcategory can match `pdf.tier1a_categories` or `pdf.tier1b_categories`. If both match,
tier 1a takes priority. Tier 2 covers all other in-scope rows. The CLI defaults to tier 1a.
Selecting a tier leaves the other tiers' manifest and text intact.
PDF responses are stored at
`data/raw/pdfs/YYYY/MM/<attachment_name>` when `pdf.keep_pdfs` is true; otherwise only the
deterministic seeded sample of up to `pdf.keep_sample_n` files is retained. The interim manifest at
`data/interim/announcement_text/manifest.parquet` has one record per
HTTP attempt: `ann_id`, `url_used`, `http_status`, `content_type`, `bytes`, `sha256`, `fetched_at`
(Asia/Kolkata), and `status` (`ok`, `no_attachment`, `not_pdf`, `http_error`, `too_large`, or
`corrupt`, plus `skipped_by_scope`). AttachHis is preferred when the publication date is
strictly more than `pdf.archive_first_older_than_days` IST calendar days old. Otherwise
AttachLive is preferred. A 404 or 410 on the preferred endpoint triggers the alternate URL.

`data/interim/announcement_text/part.parquet` stores `ann_id`, extracted `text`, total `n_pages`,
`n_chars`, parser (`pdfplumber` or `pymupdf`), extraction `status` (`ok`, `no_text`, `encrypted`,
`corrupt`, or a download status), `sha256`, timezone-aware `extracted_at`, `cid_ratio`,
`n_alpha_chars`, `readable`, and boilerplate-stripped `body_text`. `cid_ratio` is the count of
`(cid:` tokens divided by extracted word tokens. `readable` is false when it exceeds
`pdf.cid_ratio_threshold` or `n_alpha_chars` is below `pdf.min_alpha_chars`. Extraction reads no
more than `pdf.max_pages` pages and does not OCR image-only PDFs. If `pdf.keep_pdfs` is false,
the source PDF is removed only after successful text extraction; the manifest and hash remain.

### Company master and corporate actions (Phase 1)

The immutable BSE responses are stored under `data/raw/bse_master/` and
`data/raw/bse_corporate_actions/`, with `fetched_at`, request parameters and the verbatim response.
`data/interim/master/securities.parquet` accumulates dated snapshots keyed by
(`scrip_code`, `snapshot_date`): `scrip_code`, `symbol`, `company_name`, `isin`, `industry`,
`market_cap`, `group`, `status`, `snapshot_date`, `fetched_at`, `raw_file`. `market_cap` is preserved
as returned by BSE; `industry` remains nullable when BSE provides null.

`data/interim/corporate_actions/bse_actions.parquet` stores observed BSE action fields:
`scrip_code`, `short_name`, `long_name`, `ex_date`, `purpose`, `action_type`, `record_date`,
`payment_date`, `fetched_at`, `raw_file`, `source`. The Yahoo action series is stored separately in
`yfinance_actions.parquet`; it is used with BSE actions to detect recent split/bonus refreshes.

### Prices, benchmarks and quality flags (Phase 1)

`PriceProvider` in `ingest/providers/base.py` defines `get_daily_prices(ticker, start, end)` and the
standard `date`, `open`, `high`, `low`, `close`, `adj_close`, `volume` output columns. The configured
`data.price_source` selects the provider; `yfinance` remains the default. Each Yahoo batch response
is saved as CSV under `data/raw/prices_yfinance/` with an adjacent JSON envelope containing fetch
time, request parameters, columns, row count and SHA-256. IndianAPI response bodies are saved
verbatim under `data/raw/prices_indianapi/` (or `data/raw/probe/` for the diagnostic) with fetch
metadata and SHA-256. Normalized prices are partitioned at
`data/interim/prices/ticker=<encoded ticker>/year=YYYY/part.parquet`:
`date` (plain trading date), `ticker`, `open`, `high`, `low`, `close`, `adj_close`, `volume`,
`price_ticker`, `price_exchange`, `source`, `fetched_at` (Asia/Kolkata). Yahoo requests use
`auto_adjust=False` and retain both `Close` and `Adj Close`.

The official IndianAPI historical response documents `Price` and `Volume` datasets but not the full
OHLC or adjusted-close fields. Its provider leaves undocumented bar fields null, so it is limited to
cross-checking and cannot be used to persist incomplete primary price bars. Findings and probe
status are recorded in [`docs/indianapi_probe.md`](../indianapi_probe.md).

`data/interim/master/ticker_map.parquet` records the BSE scrip code, observed master symbol, chosen
NSE symbol, Yahoo ticker, mapping method, BSE/NSE names, normalized name similarity, validation
status, no-source reason, exchange and `fetched_at`. The raw NSE `EQUITY_L.csv` response is kept
under `data/raw/master/` with an immutable fetch-metadata sidecar. Mapping prefers a unique ISIN
match; symbol fallback is permitted only when BSE ISIN is missing and the configured normalized
name-similarity threshold passes. Companies with no source remain in the map with status
`no_price_source`. The primary configured benchmark is
`market.benchmark`; `market.benchmarks` contains additional Yahoo indices. The trading calendar at
`data/interim/calendar/trading_days.parquet` is the union of official BSE SENSEX archive dates and
`^NSEI` dates, excluding the current incomplete session. The BSE comparison index is stored as a
separate `BSE:<index code>` price ticker. The calendar preserves official special sessions; it does
not add off-calendar zero-volume stock rows. The primary benchmark is temporarily `^NSEI` until
`^CRSLDX` covers every official calendar date (ADR-0015).

`data/interim/dq/price_flags.parquet` records duplicate dates, non-positive prices, `high < low`,
zero volume, missing benchmark dates and close-to-close returns above the configured threshold.
Quality flags are non-destructive. Off-calendar stock rows with zero volume are removed from the
clean price table only after each removal is recorded in
`data/interim/dq/dropped_price_rows.parquet`; raw price files are unchanged.

`data/interim/dq/price_event_flags.parquet` records extreme close-to-close moves, whether an action
was found nearby, and whether the flag is resolved. Moves over the configured threshold without a
nearby action are `suspect_unadjusted`; moves with nearby corporate-action evidence are
`action_related`. Phase 2 label eligibility excludes an event when any required `[t0-1,
t0+horizon]` session intersects an `action_related` date or an unresolved `suspect_unadjusted`
date. Missing stock bars are never forward-filled; the gap is recorded in
`missing_price_bars.parquet` and events requiring that bar are marked unusable.

### `data/processed/events.parquet` (Phase 2)

All announcement columns + `t0` (date, first tradable day) + `ar_1d`, `ar_5d` (float) + `label_1d`, `label_5d` (int8) + `run_id`.

### `artifacts/predictions/<model>.parquet` (Phase 3+)

`event_id` · `fold` · `t0` · `horizon` · `y_true` · `y_prob` · `y_prob_calibrated` (Phase 6) · `run_id`

### `reports/results.csv` (Phase 2+, generated only)

`model` · `horizon` · `split` (`walk_forward` / `random`) · `pr_auc` · `precision_at_k` · `brier` · `n_test` · `positive_rate` · `run_id` · `git_sha`
