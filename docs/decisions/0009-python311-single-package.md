# ADR-0009: Python 3.11, one repo, one package

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** docs/spec/tremor-spec.md §Scope and fixed decisions

## Context

One language across data, models and app keeps the stack small.

## Decision

Python 3.11, single package `tremor` under `src/`, dependencies in `pyproject.toml` split into extras (`ingest`, `ml`, `app`, `dev`). Ruff + mypy strict + pytest enforced via pre-commit and CI.

## Consequences

Heavy ML deps are optional extras so the core installs quickly.
