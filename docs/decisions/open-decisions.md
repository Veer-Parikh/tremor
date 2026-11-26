# Open decisions

To be settled **before Phase 1** unless noted. Each becomes an ADR once decided.
Proposals from the spec are in brackets. Config keys are already wired with the proposed defaults.

| ID | Decision | Proposal | Config key | Needed by | Status |
| --- | --- | --- | --- | --- | --- |
| D1 | Date range | At least three full years up to the latest month | `data.start_date`, `data.end_date` | Phase 1 | Open |
| D2 | Company universe | A liquid subset first, widen if time allows | `data.universe` | Phase 1 | Open |
| D3 | Benchmark | Nifty 500 | `market.benchmark` | Phase 1 | Proposed → ADR-0003 |
| D4 | Significant-move threshold | Decide in Phase 2 from the return distribution; fixed % first, volatility-scaled as an ablation | `labels.threshold`, `labels.threshold_mode` | Phase 2 | Open |
| D5 | NSE announcements in or out | Out for the core | `data.exchanges` | Phase 1 | Proposed → ADR-0007 |
| D6 | Price source | yfinance for speed, bhavcopy for validation | `data.price_source` | Phase 1 | Open |

When one is decided: write the ADR, update the config, set Status here to `Decided (ADR-NNNN)`,
and log it in `memory/changelog/`.
