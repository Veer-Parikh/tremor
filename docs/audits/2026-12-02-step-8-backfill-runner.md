# Step 8 offline verification

**Date** 2026-12-02 IST. No canary or historical collector was started.

- Verified plan output against the 2,328 eligible-master estimate. It reports
  58,201 fundamental requests before cache savings, 24 Yahoo provider batches,
  and 18,195 / 23,191 / 34,848 announcement requests across the three scenarios.
- Verified CLI help and both status modes with no saved progress. Status
  does not create an output directory or modify jobs.
- Offline mocked tests covered same-host lock exclusion, independent hosts,
  interruption and resume, frozen eligibility, the rolling failure limit, and
  repeated rate-limit responses through the HTTP observer. The scheduling test
  verified that stage 5 starts after stage 3 while stages 2 and 4 are active.
  The CLI gate test verified both outcomes of `--canary-first`.
- Full check passed with 137 tests passed and 15 skipped, including coverage
  reporting. Ruff lint and formatting, strict mypy, and `git diff --check` passed.

The [runbook](../backfill_runbook.md) contains the operating instructions. Live
provider behaviour and canary attachment count remain unverified.
