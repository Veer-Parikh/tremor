# Copilot instructions

The canonical instructions for this repository are in [`AGENTS.md`](../AGENTS.md) at the repo root.
Read it before suggesting changes. Key points, in case only this file is loaded:

- Tremor predicts the probability that one BSE/NSE announcement causes an abnormal move in 1 and 5 trading days.
- **No look-ahead**: features use only data dated strictly before `t0`; announcements after 15:30 IST map to the next trading day.
- Validation is expanding-window walk-forward with purge + embargo; never random splits.
- Never edit `data/raw/`. All runs are driven by `config/config.yaml` and seeded.
- Use `log = get_logger(__name__)` from `tremor.core.logging`; never `print` in `src/`.
- Type hints everywhere; ruff + mypy strict; pytest markers `leakage`, `integration`, `slow`, `network`.
- After a change: add an entry to `memory/changelog/YYYY-MM-DD.md` and update `memory/CURRENT_STATE.md`.
