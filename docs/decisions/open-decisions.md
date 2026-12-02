# Open decisions

To be settled **before Phase 1** unless noted. Each becomes an ADR once decided.
Proposals from the spec are in brackets. Config keys are already wired with the proposed defaults.

| ID | Decision | Proposal | Config key | Needed by | Status |
| --- | --- | --- | --- | --- | --- |
| D1 | Date range | 2022-01-01 through 2026-11-30 inclusive | `data.start_date`, `data.end_date` | Phase 1 | Decided (ADR-0019) |
| D2 | Company universe | Announcement scrip codes intersected with latest BSE master | `data.universe` | Phase 1 | Decided (ADR-0013) |
| D3 | Benchmark | Nifty 50 until Nifty 500 covers the official calendar | `market.benchmark` | Phase 1 | Decided (ADR-0015) |
| D4 | Significant-move threshold | Decide in Phase 2 from the return distribution; fixed % first, volatility-scaled as an ablation | `labels.threshold`, `labels.threshold_mode` | Phase 2 | Open |
| D5 | NSE announcements in or out | Out for the core | `data.exchanges` | Phase 1 | Decided (ADR-0007) |
| D6 | Price source | yfinance with BSE-first ticker mapping; bhavcopy validation later | `data.price_source` | Phase 1 | Decided (ADR-0014) |

When one is decided: write the ADR, update the config, set Status here to `Decided (ADR-NNNN)`,
and log it in `memory/changelog/`.
