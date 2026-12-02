# ADR-0014: Use Yahoo Finance for daily prices with BSE-first ticker mapping

- **Status:** Accepted
- **Date:** 2026-12-01
- **Deciders:** project owner
- **Supersedes:** none
- **Related:** Phase 1, F3, N3, N7, ADR-0003, ADR-0015

## Context

Tremor needs daily OHLCV, split-adjusted and dividend-adjusted closes, and corporate actions for
the BSE announcement universe and configured benchmarks. The requested source is yfinance; BSE
scrip codes and BSE's observed master symbols provide the ticker mapping.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| Yahoo Finance (`yfinance`) | Supplies daily bars, `Close`, `Adj Close`, splits, dividends and index series | Coverage and historical values can change; needs independent quality checks |
| Exchange bhavcopy as primary | Exchange-native source | Not the requested source for this collection step |

## Decision

Use yfinance with `auto_adjust=False` and actions enabled. Try `<scrip_code>.BO` first; when it
returns no rows, use the validated NSE symbol from the ISIN mapping. Preserve each raw CSV response
and request metadata, and store both `Close` and `Adj Close`. Benchmark selection is governed by
ADR-0015; additional Yahoo benchmarks and a BSE SENSEX comparison remain separate series.

## Consequences

Ticker coverage, fallback selection and price anomalies are recorded in the ticker map and quality
flags. Daily prices are not treated as verified ground truth; bhavcopy validation remains future
work and must not silently replace this source decision.
