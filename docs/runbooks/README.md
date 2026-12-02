# Runbooks

Step-by-step procedures for operating the pipeline. Write one whenever you do something
operational twice. Keep each runbook short: preconditions, steps, verification, rollback.

## Index

| Runbook | Status |
| --- | --- |
| [First run from a fresh clone](first-run.md) | Ready |
| [Historical backfill runner, canary, and recovery](../backfill_runbook.md) | Runner checked offline; live canary and historical run pending |
| Regenerating all results (`make eval`) and verifying hashes | To write in Phase 6 |
| Cutting a release | To write in Phase 8 |
