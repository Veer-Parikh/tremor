# Tremor progress review, 15 December 2026

The historical study is released locally as `v0.1.0-research.1`. The original full-data study remains open. The research worktree has 103 of 116 phase checklist items checked (88.8%). Each checkbox counts once. This measures recorded tasks, not remaining effort or formal acceptance. Some work, including retraining with the new inputs, sits outside the checkboxes.

## Phase review

| Phase | Checked | Evidence and remaining work |
| --- | ---: | --- |
| 0 Setup | 9/12 | Python 3.11.18 works. Bootstrap sign-off, hook installation and full Docker checks remain open in the plan. |
| 1 Collection | 21/26 | The tier 1a PDF run finished. Resolve Stage 2 and finish quality checks, including 20 exchange comparisons, price and split checks, rerun evidence, HTTP review and the one-month chain. |
| 2 Events | 11/11 | 923,127 prepared events, 809,579 usable labels, 5.5% threshold and majority baseline on frozen data. |
| 3 Validation and structured features | 14/15 | Walk-forward and comparison runs verified. Dated sector, market cap and relative order size need source evidence. |
| 4 Text | 9/10 | Headline and category models ran. CPU encoder tested on a limited sample. Verify PDF versions and timing, plus the optional embeddings image. |
| 5 Training | 8/8 | Seven model families scored on the same historical folds. Repeat with eligible new inputs. |
| 6 Evaluation | 13/15 | Calibration, explanations, text comparison and costed backtest verified. Compare with and without market cap and examine errors by size and sector. |
| 7 Dashboard | 10/10 | Four historical views verified locally and in Docker. Refresh from saved outputs after the extended run. |
| 8 Packaging | 8/9 | Local source tag and ZIP verified. Windows replay matched eight prediction tables and 13 evaluation tables. Full Docker training replay remains. |

## Collector checkpoint

The December 15 status command and stage logs show 2,327 eligible companies, 1,338,888 announcement rows and 2,526,509 price rows. Stage 5 finished at 13:52 IST with 59,944 tier 1a attachments, 59,485 successful extractions (99.23%), 257 oversized and 202 without text. No requests remained unresolved in that stage. This count covers the runner's target and does not establish coverage of every PDF tier.

Stage 2 still reports failure with 41,954 share rows and 2,326 sector rows. The latest company-level review identifies MAHSCOOTER as the sector gap. Reconcile the failed checkpoint before final Stage 6 quality checks. The last quality run was partial on December 9.

## What the experiment establishes

Training `20261214T052315Z-74782e` used Nifty 50 and 664,834 chronological test events per horizon. The one-day headline/category logistic model achieved 0.1624 average precision against 0.0777 for majority. Five-day XGBoost achieved 0.3864 against 0.2676. These scores quantify ranking of abnormal moves in either direction. The original long-only simulation lost 78.31% after costs over 255 trades. All three later direction filters also lost money. Fresh dates are needed for confirmation.

## Next sequence

1. Resolve or document Stage 2 exceptions, complete final quality checks and preserve the frozen baseline.
2. Create a separate snapshot. Verify which PDF versions and fundamental fields were available before each event. Compare coverage and excluded rows before training.
3. Repeat the same folds and compare added features on matched events. Refresh evaluation, dashboard and release evidence, then reproduce the pipeline in Docker.

## Evidence

- Collector checkout, `artifacts/backfill/progress.json` and `logs/backfill_stage*.log`.
- Research checkout, `C:/Users/MCX/.codex/worktrees/tremor-phase-2/Tremor`, phase plans 0–8, ADR-0037, and audits `2026-12-14-pdf-text-readiness.md`, `2026-12-15-research-release.md` and `2026-12-15-boosted-direction.md`.
- `D:/TremorStorage/research/reports/results.csv`, local release-source tag and ZIP. The latest research log records 240 passing offline tests. This review inspected saved evidence without rerunning training or the test suite.
