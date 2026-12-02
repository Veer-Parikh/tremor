# ADR-0017: Prioritize PDF collection by exchange filing labels

- **Status:** Accepted
- **Date:** 2026-12-02
- **Deciders:** Project owner
- **Related:** F2, N3, Phase 1

## Context

Retrieving every in-scope attachment across the historical range requires substantially more
requests than a first pass over higher-priority filing types.

## Decision

Apply the PDF scope before tiering. Match exact category or subcategory labels after normalizing
whitespace and case. Tier 1 is the configured set of specific filing labels. Tier 2 is every
remaining in-scope filing. The CLI defaults to tier 1 and supports either tier or both. Tiers
control collection priority and do not define event eligibility or observed price impact.

## Consequences

Broad categories such as General remain available through tier 2. Selecting one tier preserves
work previously done for the other. Exact labels, supporting evidence and the projected request
cost are recorded in the [PDF scope document](../pdf_scope.md).
