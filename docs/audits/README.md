# Audits

Dated, evidence-based review reports. An audit records **what was checked, how, what was found,
and what was done about it**. Audits are append-only: re-auditing produces a new file.

File name: `YYYY-MM-DD-<topic>.md`, from [`0000-audit-template.md`](0000-audit-template.md).

## Planned audits (minimum)

| When | Topic | Checks |
| --- | --- | --- |
| End of Phase 1 | `data-collection` | 20 announcements hand-checked against the exchange site; split adjustment sample; yfinance vs bhavcopy sample |
| End of Phase 2 | `alignment-labels` | Timestamp edge cases; class balance per horizon; threshold choice evidence |
| End of Phase 3 | `leakage` | Every feature's time window; canary trips the test; walk-forward vs random-split gap |
| End of Phase 6 | `results` | Every README number traces to `results.csv` + `run_id`; calibration; costs |
| Phase 8 | `reproducibility` | Fresh clone → identical results table and hashes |
| Any time | `code-quality`, `dependencies`, `security` | As needed |

## Index

| Date | Topic | Outcome |
| --- | --- | --- |
| 2026-11-26 | [Scaffold](2026-11-26-scaffold.md) | Phase 0 skeleton verified |
