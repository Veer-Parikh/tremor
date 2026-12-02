# Historical backfill planning and recovery

The [current Step 8 runbook](../backfill_runbook.md) contains the runnable commands,
status monitoring, canary gate, and recovery instructions. The notes below record
the Step 7B planning handoff.

## Plan and prerequisites

From the repo root, run `python -m tremor.cli backfill plan` to print the current
scope, assumptions, and stage dependencies. The plan reads config and makes no requests.
The configured announcements window is 2022-01-01 through 2026-11-30 inclusive. Prices
start on 2020-11-27. The current handoff is the bounded Step 7B checkpoint.

## Execution order

1. Build the BSE master, all-status master, and validated ticker map. Reuse saved snapshots.
2. Run NSE shares and current sector ingestion against the saved mapped cohort. Use a
   pinned `--snapshot-date` for a run so its state can be found again. With no
   `--symbol` filter, fundamentals uses the saved in-universe cohort.
3. Backfill BSE announcements with the explicit inclusive `--end-date 2026-11-30`.
   Stage 2 and stage 3 may overlap. Rebuild the in-universe view after announcements
   expand the cohort and include new issuers in the fundamentals and price passes.
4. Backfill prices and configured benchmarks. Pass date overrides for smaller runs.
   Historical Yahoo downloads can reuse verified raw batches. Incremental mode uses
   its overlap window.
5. Run PDF tier 1a after BSE announcement requests finish. It can run alongside
   Yahoo or NSE collection once the required inputs are ready.
6. Run `python -m tremor.cli dq report` after the collectors finish.

## Verify and resume

- Compare the logged effective bounds and state path with the intended run before
  relying on the watermark. Keep a bounded verification run in its own config and state.
- Resume an interrupted announcements run using the same date bounds and state. A
  pending day is eligible for retry.
- Resume shares with the same start date and snapshot so completed companies and
  verified XBRLs can be reused. Resume current sectors against the same day's snapshot.
  For older snapshot dates, sector ingestion can replay cached responses.
- Resume historical Yahoo prices using the same request parameters. A batch with
  incomplete ticker coverage remains eligible for retry. Resume PDFs from the manifest
  and saved extraction records.
- Check DQ for coverage, missing quarters and stale-share ages. Preserve immutable raw
  responses and use interim tables for any derived corrections.

[Step 7B audit and measured coverage](../audits/2026-12-02-step-7b-market-cap-and-backfill-plan.md)
