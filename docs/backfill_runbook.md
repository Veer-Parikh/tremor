# Historical backfill runbook

Run commands from the Tremor repository root in PowerShell with the project's Python
environment active. The historical run reached its saved stop on 2026-12-06.
The Step 8C runner changes were verified offline. See the checkpoint audit before resuming.

## Inspect and run the canary

```powershell
python -m tremor.cli backfill plan
python -m tremor.cli backfill run --stage all --canary --max-hours 1
python -m tremor.cli backfill status --canary
```

The canary writes all raw, interim, report, log, and checkpoint files under
`artifacts/backfill/canary/`. Host locks are shared with the real runner. The canary
collects BSE announcements for January 3–14, 2022, shares and sectors for 20 eligible
companies, and prices for 50 eligible tickers over the full price window plus three
benchmarks. It then selects up to 200 attached tier 1a filings from those dates by
stable announcement ID order, forcing the old-date AttachHis preference. The target is
the smaller of 200 and the available count. The PDF stage fails when unresolved
requests remain after retry or terminal errors exceed the configured share (2% by default). DQ always reads the isolated outputs and labels its
report partial if preceding stages did not pass. The final table compares stage rows,
HTTP/data errors, 403/429 hits, and elapsed time against the request-spacing estimate.

## Historical commands

Run this combined command when ready to start the historical job. The time cap applies
to the invocation. A later invocation can resume the saved scope.

```powershell
python -m tremor.cli backfill run --stage all --canary-first --max-hours 12
```

`--canary-first` completes the isolated canary and starts the historical job automatically
only after all six canary stages pass. To run only the historical scope after a separate
successful canary, use `python -m tremor.cli backfill run --stage all --max-hours 12`.

For manual operation, start stage 1 first.

```powershell
python -m tremor.cli backfill run --stage 1
```

After stage 1 completes, run the following three commands in separate terminals. NSE,
BSE API, and Yahoo have separate OS-held locks.

```powershell
python -m tremor.cli backfill run --stage 2
python -m tremor.cli backfill run --stage 3
python -m tremor.cli backfill run --stage 4
```

After stage 3 completes, stage 5 can overlap stages 2 and 4. Run stage 6 after stages
2 through 5 complete. The combined runner handles this dependency order automatically.

```powershell
python -m tremor.cli backfill run --stage 5
python -m tremor.cli backfill run --stage 6
```

## Resume the December 6 historical checkpoint

Use the original checkout, Python environment, and configuration. With the
PDF persistence and NSE reporting-date fixes installed, the combined runner
skips completed stages and lets NSE shares and BSE PDFs overlap.

```powershell
python -m tremor.cli backfill status
python -m tremor.cli backfill run --stage all
```

Add `--max-hours` when you want a bounded session that saves a checkpoint at
the limit. The configured request spacing still applies. The PDF tables now
update in batches and on cooperative exit. Temporary PDFs remain available
until the text write succeeds. The NSE repair uses the XBRL's `DateOfReport`
only when the index date is absent and the publication timestamp is known.

## Resume after the December 9 storage move

In VS Code PowerShell, use the original collector checkout. Its usual data and
checkpoint paths now resolve to `D:/TremorStorage/collector`. The checkout's
`.venv` points to the collector runtime on D.

```powershell
Set-Location C:\Users\MCX\Projects\ML\Tremor
.\.venv\Scripts\python.exe -m tremor.cli backfill status
.\.venv\Scripts\python.exe -m tremor.cli backfill run --stage all
```

Use the default `config/config.yaml` for the existing historical checkpoint.
The status output may still show an old Stage 6 heartbeat from the disk-full
interruption. The runner skips completed stages and schedules the remaining
checks using the original checkpoint. See the [migration audit](audits/2026-12-09-windows-storage-migration.md).

## Request and raw disk budgets

Estimates use 2,328 eligible active A/B companies with unique validated NSE ISIN matches,
one XBRL per quarterly slot from 2021-Q1 through
2026-Q3, and configured Yahoo provider batches of up to 100 symbols. Stage 1 determines
actual membership. The rebuilt plan uses 18/25 pages per quiet/results weekday,
three pages per weekend day, and a 30% results blend. Measured rates are 1.506 s per
fundamentals request, 1.603 s per announcement page, 3.163 s per price symbol, and
2.2 s per PDF. Simultaneous stages can reduce elapsed time.

Stage 1 freezes the eligible cohort by snapshot date under `artifacts/backfill_eligible/`.
Later price-source availability does not change which companies qualify.

| Stage | Expected duration | Estimated raw disk |
| --- | ---: | ---: |
| 1 · Master and mapping | 0.03 h | About 7 MiB at roughly 90 kB per cached master response, plus the equity list and actions |
| 2 · Shares and sector | 24.34 h before sector bulk/cache savings | About 22.4 GiB assuming ~334 kB per XBRL plus base64 overhead, ~51 kB per index, and ~3 kB per quote. Revisions and off-cycle filings can increase this. |
| 3 · Announcements | 10.95 h quiet, 12.15 h blended, 14.95 h results | About 1.58, 1.75, or 2.16 GiB at ~69 kB per saved page |
| 4 · Prices | 24 provider batches, about 2.05 h | About 0.20 GiB at ~58 bytes per symbol-session and ~1,500 sessions, before retries or alternate symbols |
| 5 · Tier 1a PDFs | 37.69 h at 2.2 seconds per attachment | About 71 GiB transferred if mean size stays near 1.24 MB. Roughly 2.2 GiB retained with 50 samples and an illustrative 3% of responses retained for unsupported extraction. Monitor actual disk usage. |
| 6 · DQ | 0 request hours | No raw data |

If historical progress exists, `backfill plan` also prints the remaining workload and
wall-clock estimate using the real run’s Stage 2 and 3 throughput. Cooldown, PDF
fallback, and local DQ time are additional.

The canary spacing estimates are about 12 s, 12.5 min, 3.4 min, 1.3 min, 5 min, and
zero for stages 1 through 6. Live timings may be longer.

## Status, stopping, and recovery

```powershell
python -m tremor.cli backfill status
python -m tremor.cli backfill status --canary
```

The combined runner prints one line per stage every five minutes. The historical
checkpoint is `artifacts/backfill/progress.json`. Historical stage logs are under
`logs/backfill_stage<N>.log`. Status reads the last atomic checkpoint. It shows the
current spacing, ETA, final failures, recovered retries, auto-resume count, and the
last heartbeat. The runner writes a heartbeat at least every 60 seconds while a stage
is active or cooling down. A timestamp older than the interval can indicate a stall
or a stopped runner. During cooldown, status also shows the scheduled resume time.
Older checkpoints distinguish legacy attempt failures from new final failures.

- A retried request contributes one final outcome to the breaker. A successful retry
  increments `retried`. Failed requests count after their configured retries are
  exhausted. A stage pauses when failures exceed 5% in the last 300 final requests
  after a full window, or immediately on the third consecutive HTTP 403/429 response.
- Only that stage cools down, for ten minutes. The runner resumes it from disk up to
  six times per invocation. A further trip records `needs_attention` and gives the
  reason. Independent stages keep running. Dependent stages wait. If collection
  cannot finish, the runner can produce a partial DQ report from available outputs.
- Consecutive transport failures delay the next request by 30, 60, then 120 seconds.
  Success resets this backoff. A BSE announcement transport error also increases
  spacing by 25%, up to three seconds with the current 1.5 s base. Fifty consecutive
  successful announcement responses restore normal spacing.
- An NSE archive filing 404/410 is handled as unavailable. A BSE attachment 404/410
  can trigger archive/live fallback. Final terminal attachment failures are checked
  against the configured error share.
- Ctrl-C and `--max-hours` prevent new requests and let in-flight collector calls
  reach a checkpoint. A blocking request or local write can extend shutdown beyond
  the requested time cap.
- After a crash, rerun the same stage or combined command with the same configuration
  and mode. The OS releases host locks when a process exits. Leave the lock files,
  progress file, and raw responses in place. A stale saved `running` status can be
  resumed. The breaker window starts fresh while request totals remain cumulative.
- Successful stages are skipped. Incomplete stages reuse BSE pages and day state,
  NSE filing/sector caches, verified Yahoo raw batches, or the PDF manifest. A BSE day
  is complete only when saved page coverage and the archived exchange-row count match
  BSE ROWCNT. Historical resumes reuse good pages and fetch missing page numbers.
  A changed ROWCNT or conflicting page shape triggers a fresh daily snapshot.
  Normalized announcements retain one row per announcement ID. Completed sector
  lookups remain available on a later day under the same run.
- Failed units get one final cached retry pass. NSE historical filing 404/410 responses
  are recorded as unavailable and reused on resume. DQ can still run offline when a
  stage remains incomplete.
- If your input config changed, retain the existing run artifacts and start a new
  scope in a separate workspace or restore the original config to resume.

## Keep Windows awake during the combined run

Plug in the machine and open Windows Settings. Search for sleep settings and set the
plugged-in sleep timeout to **Never** for the duration of the run. Screen timeout can
stay enabled. Keep the laptop lid open if closing it puts the computer to sleep.
Restore your normal plugged-in timeout afterward.

The PowerShell example below sets the calling thread’s execution state for the
in-session command. The GUI sleep setting applies independently of the shell.
[Microsoft documentation on Windows execution state](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-setthreadexecutionstate)

```powershell
Add-Type -TypeDefinition @'
using System.Runtime.InteropServices;
public static class TremorAwake {
    [DllImport("kernel32.dll")]
    public static extern uint SetThreadExecutionState(uint flags);
}
'@
if ([TremorAwake]::SetThreadExecutionState([uint32]2147483649) -eq 0) {
    throw "Windows rejected the keep-awake request"
}
try {
    python -m tremor.cli backfill run --stage all --canary --max-hours 1
} finally {
    [void][TremorAwake]::SetThreadExecutionState([uint32]2147483648)
}
```
