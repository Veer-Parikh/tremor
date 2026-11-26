# memory/

Project memory that survives between sessions and between assistants. Two kinds of file:

| File | What it is | How it changes |
| --- | --- | --- |
| [`CURRENT_STATE.md`](CURRENT_STATE.md) | Live snapshot: current phase, done, next steps, blockers, open decisions | **Overwritten** to stay current |
| `changelog/YYYY-MM-DD.md` | Every change made on that date, with time, author, why, files | **Append-only**; never edit past entries |

Read `CURRENT_STATE.md` + the latest changelog at the start of every session.
Write to both at the end of every session (AGENTS.md §2–3).

## Changelog entry format

One file per calendar day (IST). Newest entry at the **bottom** of the file.

```markdown
## HH:MM IST — <short title>

- **Author:** <human name | Claude Opus 5.5 | Codex | Copilot | …>
- **Phase:** <N>
- **Type:** feat | fix | test | docs | infra | refactor | decision | data | experiment
- **What:** what changed, in one to three bullets
- **Why:** the reason or the requirement / ADR it serves
- **Files:** paths touched (globs fine)
- **Results:** numbers produced, with run_id (only for data/experiment entries)
- **Follow-ups:** anything left open
```

## Rules

- Record *every* change, including config tweaks, dependency additions and failed experiments —
  failed experiments are results too.
- Use absolute dates (`2026-11-26`), never "yesterday".
- Numbers must cite a `run_id` or a file in `reports/` (N8).
- Decisions are summarised here but justified in an ADR (`docs/decisions/`); link it.
- Don't paste large logs; link to `logs/` run ids or audit reports instead.
