# Roadmap

Nine phases, 0 to 8. Phases 0–6 are the core (about three weeks); the dashboard and polish
add roughly one more week. Testing is built into every phase, not saved for the end.

**Rule:** a phase starts only when the previous phase's exit criteria pass. The Phase 7
dashboard starts only after Phase 6 passes (ADR-0012).

| Phase | Plan | Effort | Requirements | Status |
| --- | --- | --- | --- | --- |
| 0 | [Setup](phases/phase-0-setup.md) | half a day | F14, N2, N6 | In progress |
| 1 | [Data gathering](phases/phase-1-data-gathering.md) | Week 1, about 3 days | F1, F2, F3, F4, N3, N4, N7 | In progress (Step 8 runner implemented; live canary pending) |
| 2 | [Clean, align, label, majority baseline](phases/phase-2-clean-align-label.md) | Week 1, about 2 days | F5, F6, F8 (majority) | Not started |
| 3 | [Walk-forward harness and structured features](phases/phase-3-walkforward-structured.md) | Week 2, about 2 days | F7, F8, F9, N1 | Not started |
| 4 | [Text features](phases/phase-4-text-features.md) | Week 2, about 1 day | F7, N1, N5 | Not started |
| 5 | [Model training](phases/phase-5-model-training.md) | Week 2 end to Week 3 start, about 3 days | F8, F9 | Not started |
| 6 | [Evaluation and backtest](phases/phase-6-evaluation-backtest.md) | Week 3, about 4 days | F10, F11, F12, N8 | Not started |
| 7 | [Frontend dashboard](phases/phase-7-dashboard.md) | about 2 to 3 days | F13 | Not started |
| 8 | [Packaging, documentation, final checks](phases/phase-8-packaging-docs.md) | about 2 days | F14, N2, N8 | Not started |

## Stretch goals (only after the core is done)

- Up vs down direction as a three-class label
- FastAPI scoring endpoint (would add an `api` service in `infra/docker/compose.yaml`)
- NSE announcements alongside BSE

## Requirement → phase traceability

See [`../requirements/requirements.md`](../requirements/requirements.md).
