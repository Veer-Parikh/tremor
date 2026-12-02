# Historical backfill runbook

Run commands from the Tremor repository root in PowerShell with the project's Python
environment active. The Step 8 handoff verified the runner with offline tests. The live
canary and historical backfill are pending.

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
stable announcement ID order, forcing the old-date AttachHis preference. A shortage
fails the PDF stage even after exercising the available attachments. DQ reads the
isolated outputs after the required stages pass. The final table compares stage rows,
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

## Request and raw disk budgets

Estimates use 2,328 eligible active A/B companies with unique validated NSE ISIN matches,
1.5 seconds per observed HTTP request, one XBRL per quarterly slot from 2021-Q1 through
2026-Q3, and configured Yahoo provider batches of up to 100 symbols. Stage 1 determines
actual membership. Quiet/result weekdays use 13/26 pages, weekends use three, and the
blend assumes 30% results weeks. Times exclude extra requests, transfers, retry delays,
and parsing. Requests are per stage, so simultaneous stages can reduce elapsed time.

Stage 1 freezes the eligible cohort by snapshot date under `artifacts/backfill_eligible/`.
Later price-source availability does not change which companies qualify.

| Stage | Expected request spacing | Estimated raw disk |
| --- | ---: | ---: |
| 1 · Master and mapping | 0.03 h | About 7 MiB at roughly 90 kB per cached master response, plus the equity list and actions |
| 2 · Shares and sector | 24.25 h before sector bulk/cache savings | About 22.4 GiB assuming ~334 kB per XBRL plus base64 overhead, ~51 kB per index, and ~3 kB per quote. Revisions and off-cycle filings can increase this. |
| 3 · Announcements | 7.58 h quiet, 9.66 h blended, 14.52 h results | About 1.17, 1.49, or 2.24 GiB at ~69 kB per saved page |
| 4 · Prices | 24 provider batches, about 0.97 h at one HTTP chart per symbol | About 0.20 GiB at ~58 bytes per symbol-session and ~1,500 sessions, before retries or alternate symbols |
| 5 · Tier 1a PDFs | 25.70 h at one request per attachment | About 71 GiB transferred if mean size stays near 1.24 MB. Roughly 2.2 GiB retained with 50 samples and an illustrative 3% of responses retained for unsupported extraction. Monitor actual disk usage. |
| 6 · DQ | 0 request hours | No raw data |

The canary spacing estimates are about 12 s, 12.5 min, 3.4 min, 1.3 min, 5 min, and
zero for stages 1 through 6. Live timings may be longer.

## Status, stopping, and recovery

```powershell
python -m tremor.cli backfill status
python -m tremor.cli backfill status --canary
```

The combined runner prints one line per stage every five minutes. The historical
checkpoint is `artifacts/backfill/progress.json`; historical stage logs are
`logs/backfill_stage<N>.log`. Status reads the last atomic checkpoint. While a request
is in flight, the ETA and elapsed values reflect the most recent update.

- The breaker stops new requests when failures exceed 2% in the last 100 observed
  requests, once at least 50 requests have been observed, or after three consecutive
  responses in the 403/429 set. HTTP status 400 and above and transport exceptions
  count as failures. Stop and inspect logs before resuming after a breaker trip.
- Ctrl-C and `--max-hours` prevent new requests and let in-flight collector calls
  reach a checkpoint. A blocking request or local write can extend shutdown beyond
  the requested time cap.
- After a crash, rerun the same stage or combined command with the same configuration
  and mode. The OS releases host locks when a process exits. Leave the lock files,
  progress file, and raw responses in place. A stale saved `running` status can be
  resumed. The breaker window starts fresh while request totals remain cumulative.
- Successful stages are skipped. Incomplete stages reuse BSE pages and day state,
  NSE filing/sector caches, verified Yahoo raw batches, or the PDF manifest. The
  expiry of a current sector snapshot can require a fresh day of sector lookups.
- If your input config changed, retain the existing run artifacts and start a new
  scope in a separate workspace or restore the original config to resume.

## Keep Windows awake during the combined run

Plug in the machine. In the same PowerShell window, use a process-scoped execution
request so Windows can turn off the display while keeping the machine awake. This
does not change permanent power settings. Keep the laptop lid open if closing it sleeps
the computer.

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
