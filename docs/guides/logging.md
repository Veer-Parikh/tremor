# Logging guide

Implementation: `src/tremor/core/logging.py`, `src/tremor/core/timing.py`. Decision: ADR-0011.

## Rules

1. In every module: `log = get_logger(__name__)`. No `print` in `src/` (ruff `T20` fails the build).
2. Only entry points call `setup_logging(...)` — `cli.py`, the Streamlit app, tests.
3. Wrap every pipeline stage:

   ```python
   from tremor.core.timing import log_stage

   with log_stage("prep.labels", horizon=5) as stage:
       stage["rows_in"] = len(events)
       out = build_labels(...)
       stage["rows_out"] = len(out)
   ```

   This logs start, end, duration, your counters, and a full traceback on failure.
4. Structured context goes in `extra={"ctx": {...}}`, not in the message string:

   ```python
   log.warning("dropped rows", extra={"ctx": {"reason": "null ts_ist", "n": 12}})
   ```

5. **Every dropped/filtered row is logged with a count and a reason** (data honesty).
6. Never log secrets, cookies or full HTTP bodies. Log URLs, status codes, counts, durations.

## Levels

| Level | Use for |
| --- | --- |
| DEBUG | Per-item detail (one request, one fold's params) |
| INFO | Stage start/end, counts, saved artifact paths, metric summaries |
| WARNING | Recoverable problems: parse fallback to headline, retry, skipped day, unimplemented stage |
| ERROR | A stage failed; the run will stop or produce partial output |

## Outputs

| Sink | Format | Where |
| --- | --- | --- |
| Console (stderr) | Human-readable, or JSON when `TREMOR_LOG_FORMAT=json` (default in Docker) | terminal / `docker logs` |
| File | Always JSON lines, rotated (`rotate_mb`, `backups`) | `logs/tremor.log` |

Every record has `run_id` (e.g. `20261126T101500Z-a1b2c3`). Save it into artifacts
(`results.csv`, predictions) so any number can be traced back to the run log.

## Querying logs

```bash
# all failures from one run
duckdb -c "select ts, logger, msg, exc from read_json_auto('logs/tremor.log') where run_id='<id>' and level='ERROR'"
```
