# ADR-0005: Parquet files queried with DuckDB, no database server

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** docs/spec/tremor-spec.md §Scope and fixed decisions

## Context

Laptop-scale data (N5); no need for a server.

## Decision

All tables are Parquet files in zones `data/raw` → `data/interim` → `data/processed`; queried with DuckDB or pandas. Raw is append-only and never edited.

## Consequences

No concurrent writers. Paths are resolved only via `tremor.core.paths.table_path`.
