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

- [Step 8 offline backfill runner verification](2026-12-02-step-8-backfill-runner.md)

- [Step 7B market cap and backfill readiness](2026-12-02-step-7b-market-cap-and-backfill-plan.md)

- [Historical config correction and split-tier projection](2026-12-02-config-correction.md)
- [Step 7 point-in-time shares and sector probe](../marketcap_sector_probe.md)

- [Step 6D backfill readiness](2026-12-02-step-6d-backfill-readiness.md)

- [Step 6C PDF tiers and historical survivorship](2026-12-02-step-6c-pdf-tiers-survivorship.md)

| Date | Topic | Outcome |
| --- | --- | --- |
| 2026-11-26 | [Scaffold](2026-11-26-scaffold.md) | Phase 0 skeleton verified |
| 2026-12-01 | [Step 3 identity and calendar](2026-12-01-step-3-identity-calendar.md) | Pass with follow-ups; calendar unchanged |
| 2026-12-01 | [HEG 2026-09-07 move](hegam_2026-09-07.md) | Corporate-action-related ex-date repricing; Yahoo close matches BSE traded close |
| 2026-12-01 | [Step 3B price data](2026-12-01-step-3b-price-data.md) | 247-date official calendar, price gaps recorded, BSE cross-check complete |
| 2026-12-01 | [Step 6 universe and PDFs](2026-12-01-step-6-universe-pdfs.md) | Active-group coverage, in-universe PDF checkpoint, and historical source probes |
| 2026-12-01 | [Step 6B universe and PDFs](2026-12-01-step-6b-universe-pdfs.md) | A/B category scope, all-status survivorship, PDF/text quality, and label-window safeguards |
- [Step 8B canary diagnosis and measured plan, 2026-12-02](2026-12-02-step-8b-canary-diagnosis.md)
- [Step 8C historical checkpoint integrity and recovery, 2026-12-03](2026-12-03-step-8c-backfill-recovery.md)
- [Windows storage migration, 2026-12-09](2026-12-09-windows-storage-migration.md)
- [Project progress across the collector and research worktrees, 2026-12-15](2026-12-15-project-progress.md)
- [Existing-data release and research location, 2026-12-16](2026-12-16-research-release.md)
