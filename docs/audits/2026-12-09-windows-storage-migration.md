# Windows storage migration, 2026-12-09

The shares and PDF collectors stopped after C ran out of space. The latest
saved historical checkpoint remained readable and its signature matched the
original collector config. Its snapshot date is 2026-12-02.

| Checkpoint stage | Saved completed requests | Estimated requests remaining |
| --- | ---: | ---: |
| 2, shares | 38,971 | 19,230 |
| 5, PDFs | 32,789 | 28,882 |

Stage 6 retained a `running` label from the interrupted quality check.
The saved heartbeat predates the migration and no collector process was active
during cutover. The original checkpoint and its history were preserved.

## Storage layout

| Use | Physical Windows storage |
| --- | --- |
| Operator collection | `D:/TremorStorage/collector` |
| Research worktree and historical snapshots | `D:/TremorStorage/research` |
| Bounded week checkpoint | `D:/TremorStorage/week-checkpoint` |

The checkout's `data`, `artifacts`, `logs`, and `reports` directories are
Windows junctions to their matching D folders. This keeps VS Code tasks,
relative config values, and stored source references usable. It also preserves
the original backfill config signature. The saved research YAMLs and the week
config reference their new storage directly. Docker Compose uses the local,
ignored `.env` value `TREMOR_STORAGE_ROOT` for host storage mounts.

## Verification

The copy check matched relative paths and SHA-256 contents for 123,560 files
before switching paths. The three verification summaries and copy logs are
under `D:/TremorStorage`. The collector could load its existing checkpoint
through its regular config. The research worktree read the prepared Parquet
footer and evaluation CSV from the relocated historical snapshot. The
copy verification precedes the deliberate path-only YAML updates.

The move relocated 19.4 GiB of file content. C showed about 20.1 GiB free after
the verified originals were removed. An atomic checkpoint-style write reached
D, and Parquet metadata opened for the saved shares, PDF manifest and PDF text
tables. Compose resolved the configured data mounts to D for both checkouts.

The collector's VS Code Python environment is under
`D:/TremorStorage/collector-venv`, using an independent Python 3.11.18 base on D.
It uses the collector source in the original checkout. The dependency check
passed, and the linked `.venv` ran `backfill status` and opened the existing
checkpoint. Collection was left at its saved checkpoint during verification.

See the [PowerShell resume steps](../backfill_runbook.md#resume-after-the-december-9-storage-move).

## 10:44 IST follow-up

The resumed collector process was active. Stages 2 and 5 had current heartbeats
and had advanced to 39,577 and 33,257 completed requests, respectively. Both
reported zero data errors. The share, PDF manifest, and PDF text tables on D
had current write times. The `No space left on device` strings were retained
from the preceding interruption. Stage 6 still carried its December 8 heartbeat.

## 14:54 IST follow-up

Run `20261209T045850Z-bde762` stopped with its checkpoint on D. Stage 2 saved
41,954 share rows and 2,326 sector rows. `MAHSCOOTER` is the only missing
sector in the frozen universe, and the share checkpoint shows zero unresolved
companies. The two final NSE quote failures were the sector lookup and its
final pass.

Stage 5 stopped at 14:46 IST when the BSE response timed out while streaming
a PDF body. The timeout escaped the download loop and ended the stage. It
saved 38,237 completed requests. The Parquet footers on D still reported
37,891 extracted-text rows and 38,152 manifest rows. Stage 6 then recorded
partial data quality. No active backfill process was found during the check.
