# Tremor

Tremor reads a BSE/NSE corporate announcement and estimates a calibrated probability that the
company's stock makes an abnormal move relative to its configured benchmark within 1 and 5 trading
days. Its priorities are point-in-time data alignment, leakage-free evaluation, and auditable
collection—not live trading or investment advice.

## Install

Requires Python 3.11. Install the project and its data, modeling, dashboard, and development extras:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[ingest,ml,app,dev]"
```

On systems with GNU Make, use `make install`. The Windows equivalent is
`.\infra\scripts\tremor.ps1 install`.

## Environment

Copy `.env.example` to `.env`. Add `INDIANAPI_KEY` only if you are explicitly probing or
cross-checking IndianAPI; Yahoo Finance and BSE collection do not need that key. Never commit `.env`
or put credentials in configuration or source files.

All collection dates, paths, source choices, delays, retry limits, and benchmark names are read from
`config/config.yaml`. Use `--config PATH` to run with a separate configuration.

## Commands

The CLI can be invoked as `python -m tremor.cli` (or `tremor` after installation):

```powershell
# The ordered data pipeline: master -> master map -> announcements incremental
# -> prices incremental -> DQ report
make data

# Individual collection and mapping steps
python -m tremor.cli ingest master
python -m tremor.cli ingest master-all-groups
python -m tremor.cli master map
python -m tremor.cli ingest announcements --mode incremental
python -m tremor.cli ingest announcements --mode backfill
python -m tremor.cli ingest announcements --mode backfill --end-date 2026-11-30
python -m tremor.cli ingest pdfs --tier 1a --start-date 2026-11-23 --end-date 2026-11-30
python -m tremor.cli ingest prices --mode incremental
python -m tremor.cli ingest prices --mode backfill --limit 20

# Quality checks and provider comparisons
python -m tremor.cli dq report
python -m tremor.cli dq flags
python -m tremor.cli backfill plan
python -m tremor.cli prices crosscheck --sample 30 --days 30 --secondary bse_bhavcopy
python -m tremor.cli prices crosscheck --sample 30 --days 30 --secondary indianapi

# Other Make targets
make backfill
make schedule
make dq
make check
```

`make data` accepts `CONFIG`, `LIMIT`, and `END_DATE` overrides, for example:
`make data CONFIG=config/checkpoint.yaml LIMIT=20 END_DATE=2026-11-30`. The optional `END_DATE`
limits the announcement run as well as the configured price interval. The backfill command can
cover the full configured range and may take a long time; choose a bounded configuration when
testing.

PDF ingestion defaults to tier 1a. Use `--tier 1b` for results, board outcomes and related
filings, `--tier 2` for other in-scope filings, or `--tier all` for all three.
See the [PDF scope and tier evidence](docs/pdf_scope.md).
Announcement backfills default to `data.end_date`. Pass `--end-date` to override the
inclusive cap and use a separate config and state file for verification runs. Every run logs
the effective bounds and state path before fetching.
By default, price downloads begin `prices.lookback_days` calendar days before
`data.start_date`. An explicit price `--start-date` overrides that date.

`backfill plan` is offline. For a bounded fundamentals check, use
`ingest fundamentals --kind shares --symbol HEGAM --snapshot-date YYYY-MM-DD`
or `--kind sector`. Repeat `--symbol` for more issuers. Pin the snapshot date to resume
the same collection run.

The [backfill runbook](docs/backfill_runbook.md) documents the isolated canary,
historical orchestration, host locks, and `backfill status`.

## Data layout

| Path | Contents |
|---|---|
| `config/config.yaml` | Validated run settings and configured market benchmark/calendar sources |
| `data/raw/` | Immutable BSE, NSE, Yahoo and other source responses with fetch metadata |
| `data/interim/` | Normalized announcements, dated company master, ticker map, prices, calendar and DQ tables |
| `data/raw/pdfs/YYYY/MM/` | Immutable announcement PDF responses, retained only for `pdf.keep_sample_n` samples by default |
| `data/interim/announcement_text/` | PDF attempt manifest and extracted text records |
| `data/processed/` | Later-phase aligned event and label tables |
| `artifacts/` | Collector watermarks, caches and model artifacts |
| `reports/` | Generated quality and provider-comparison reports |
| `src/tremor/` | CLI, collectors, providers, validation and pipeline modules |
| `tests/fixtures/` | Small offline samples used by network-blocked tests |

Never edit `data/raw/`; transforms and corrections belong in `data/interim/` or later data zones.
The default benchmark is `^NSEI` until `^CRSLDX` covers every date in the official BSE-plus-`^NSEI`
calendar (ADR-0015). The calendar excludes the current incomplete session and retains official
special sessions.

## Known limits

- BSE collection uses unofficial exchange endpoints. Responses and field mappings are preserved
  for review; endpoint behavior can change.
- Yahoo Finance currently provides no usable `.BO` data for the tested BSE scrips. Mapping prefers
  validated NSE symbols by ISIN; BSE-only companies without a verified alternative remain visible
  with `mapping_method=none` and have no price source. Yahoo histories can omit or revise bars.
- Announcements published on non-trading days are retained. The alignment stage maps them to the
  next trading day; timestamps strictly after 15:30 IST also move to the next trading day.
- PDF collection applies `universe.groups` and `universe.require_nse_listing` only to a derived
  in-universe announcement view; raw and normalized announcement tables remain complete. PDF text
  extraction is capped at `pdf.max_pages`, does not OCR scanned files, and records encrypted
  documents without attempting password guesses. The configured PDF category scope uses observed
  category/subcategory values; excluded rows are recorded as `skipped_by_scope`.
- Price-event flags without a nearby corporate action are marked `suspect_unadjusted`. Any event
  whose required label window touches an unresolved suspect date is excluded from labels.
- Provider cross-checks are diagnostics, not a guarantee of correct total returns or complete
  corporate-action adjustments. Missing bars are never forward-filled.

## Data use and licensing

This is a non-commercial personal research project. BSE exchange data and Yahoo Finance data are
for personal research only and must not be redistributed. Respect each source's terms and configured
rate limits.

## Project status

See [`memory/CURRENT_STATE.md`](memory/CURRENT_STATE.md) for phase status and
[`AGENTS.md`](AGENTS.md) for contributor requirements. Model results are generated into
`reports/results.csv`; do not type result numbers into this README.
