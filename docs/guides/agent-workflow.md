# Working with coding assistants (Claude, Codex, Copilot, …)

The repo is designed so any assistant, in any session, can pick up where the last one left off.

## Entry points per tool

| Tool | Reads automatically | Which points to |
| --- | --- | --- |
| Claude Code | `CLAUDE.md` | `AGENTS.md` (imported) |
| OpenAI Codex | `AGENTS.md` | — |
| GitHub Copilot | `.github/copilot-instructions.md` | `AGENTS.md` |
| Others / humans | `README.md` | `AGENTS.md` |

## Prompt template for a new session

> Read AGENTS.md, memory/CURRENT_STATE.md, the latest memory/changelog entry, and the active phase
> plan. Then implement the next unticked task in that plan using TDD. Follow the end-of-session
> protocol when finished.

## Hand-off quality bar

A session is finished only when the next assistant could continue **without asking you anything**:

- Changelog entry written (what, why, files, follow-ups).
- `CURRENT_STATE.md` → "Next steps" is concrete (file + function + test name).
- Half-done work is noted in the phase plan's "Notes / handoff log".
- No failing tests left unexplained.

## Asking an assistant to review

Point it at `docs/audits/0000-audit-template.md` and a scope (e.g. "leakage audit of
`features/structured.py`"). The result goes to `docs/audits/YYYY-MM-DD-<topic>.md`.
