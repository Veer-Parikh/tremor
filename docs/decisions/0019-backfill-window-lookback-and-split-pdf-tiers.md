# ADR-0019: Correct the historical window and split the PDF priority tier

- **Status:** Accepted
- **Date:** 2026-12-02
- **Deciders:** Project owner
- **Related:** D1, F2, F3, F7, ADR-0017, ADR-0018

## Decision

Use the inclusive announcement range 2022-01-01 through 2026-11-30. The default
daily-price start is 400 calendar days earlier (2020-11-27) to support trailing
volatility and volume features. Explicit price start dates remain supported.

Use PDF tier 1a for transaction, order, financing, buyback, clarification and management
filings. Use tier 1b for results, earnings, board outcomes, credit and payouts.
Tier 2 is the remaining scoped cohort. Default the CLI to 1a and prefer 1a when the
exchange category and subcategory point to different tiers.

## Consequences

The date choice closes D1. Execution of the historical backfill is a separate decision.
The previous single-tier estimates are historical. New projections are documented in the
[config correction audit](../audits/2026-12-02-config-correction.md).
