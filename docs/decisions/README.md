# Decisions (ADRs)

Architecture Decision Records: *why* Tremor is built the way it is. Read this index at the
start of every session. Never contradict an Accepted ADR without writing a superseding one.

## How to add one

1. Copy `0000-template.md` to `NNNN-short-slug.md` (next free number).
2. Fill Context / Decision / Consequences; status `Proposed` until the owner agrees, then `Accepted`.
3. Add a row below and a line in today's `memory/changelog/` entry.
4. To reverse a decision: new ADR with `Supersedes: ADR-XXXX`; set the old one to `Superseded by ADR-YYYY`.

Unresolved questions live in [`open-decisions.md`](open-decisions.md) until they become ADRs.

## Index

| ADR | Title | Status | Date |
| --- | --- | --- | --- |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions as ADRs | Accepted | 2026-11-26 |
| [0002](0002-prediction-unit-and-label.md) | One announcement is the unit; two binary abnormal-move labels | Accepted | 2026-11-26 |
| [0003](0003-benchmark-nifty500.md) | Nifty 500 benchmark, switchable in config | Accepted | 2026-11-26 |
| [0004](0004-after-close-timing-rule.md) | After-close announcements react on the next trading day | Accepted | 2026-11-26 |
| [0005](0005-storage-parquet-duckdb.md) | Parquet files queried with DuckDB, no database server | Accepted | 2026-11-26 |
| [0006](0006-walk-forward-validation.md) | Expanding-window walk-forward with purge and embargo | Accepted | 2026-11-26 |
| [0007](0007-bse-first-nse-stretch.md) | BSE-only core; NSE as a stretch goal | Accepted | 2026-11-26 |
| [0008](0008-docker-infra-layout.md) | Docker for reproducible runs; infra lives in `infra/` | Accepted | 2026-11-26 |
| [0009](0009-python311-single-package.md) | Python 3.11, one repo, one package | Accepted | 2026-11-26 |
| [0010](0010-agent-agnostic-docs-memory.md) | Agent-agnostic instructions, docs and memory | Accepted | 2026-11-26 |
| [0011](0011-observability-logging.md) | Structured logging with run ids | Accepted | 2026-11-26 |
| [0012](0012-dashboard-read-only-last.md) | Read-only Streamlit dashboard, built after evaluation | Accepted | 2026-11-26 |
| [0013](0013-announcement-derived-universe.md) | Derive the collection universe from announcements and the BSE master | Accepted | 2026-12-01 |
| [0014](0014-yfinance-price-source.md) | Use Yahoo Finance for daily prices with BSE-first ticker mapping | Accepted | 2026-12-01 |
| [0015](0015-nifty50-until-nifty500-complete.md) | Use Nifty 50 until Nifty 500 covers the official calendar | Accepted | 2026-12-01 |
| [0016](0016-price-event-label-exclusion.md) | Exclude action-related and unresolved suspect-price windows from labels | Accepted | 2026-12-01 |
| [0017](0017-pdf-priority-tiers.md) | Prioritize PDF collection by exchange filing labels | Accepted | 2026-12-02 |
| [0018](0018-pdf-archive-first.md) | Prefer the BSE archive for older PDFs | Accepted | 2026-12-02 |
| [0019](0019-backfill-window-lookback-and-split-pdf-tiers.md) | Correct the historical window and split the PDF priority tier | Accepted | 2026-12-02 |
| [0020](0020-known-on-shares-and-nse-sector.md) | Store filing availability and one NSE sector taxonomy | Accepted | 2026-12-02 |
| [0021](0021-backfill-runner-coordination.md) | Coordinate historical stages by host and checkpoint | Accepted | 2026-12-02 |
| [0022](0022-backfill-item-resolution.md) | Require backfill items to resolve before marking a stage complete | Accepted | 2026-12-02 |
| [0023](0023-stage-local-backfill-recovery.md) | Recover backfill stages independently | Accepted | 2026-12-03 |
| [0035](0035-windows-storage-location.md) | Relocate local Windows storage and preserve checkpoint identity | Accepted | 2026-12-09 |
