# ADR-0006: Expanding-window walk-forward with purge and embargo

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** docs/spec/tremor-spec.md §Scope and fixed decisions

## Context

Random splits leak future information across time and overlapping 5-day windows, inflating results.

## Decision

Validation uses an expanding-window walk-forward splitter. A purge gap ≥ the longest label horizon and an embargo separate train and test. Hyperparameters, TF-IDF vocabularies and calibrators are fitted inside training folds only. The same folds are used for every model. A random-split score is computed once, deliberately, to report the inflation gap.

## Consequences

Fewer effective training rows in early folds. `purge_days >= max(horizons)` is enforced by the config validator.
