# Tremor docs

The big picture for humans and coding assistants. Start with [`../AGENTS.md`](../AGENTS.md).

| Folder | Holds | Read when |
| --- | --- | --- |
| [`spec/`](spec/) | The original architecture, requirements and plan (source of truth for intent) | Onboarding; any scope question |
| [`architecture/`](architecture/) | Layer overview, data contracts, repo layout | Before touching a component |
| [`requirements/`](requirements/) | F1–F14, N1–N8 with phase, owner module and the test that checks each | Planning, review, "is this done?" |
| [`decisions/`](decisions/) | ADRs (why things are the way they are) + open decisions | Every session start (index only) |
| [`plans/`](plans/) | Roadmap + one implementation plan per phase (`phases/`) | Every session: the active phase is your task list |
| [`audits/`](audits/) | Dated review reports: data quality, leakage, code, results | Before marking a phase done; after incidents |
| [`guides/`](guides/) | How-tos: development, testing, logging, Docker, agent workflow | When doing that kind of work |
| [`runbooks/`](runbooks/) | Step-by-step operational procedures (full data refresh, recovering a failed run) | When operating the pipeline |

## Where things go

| You produced… | Put it in |
| --- | --- |
| A choice between alternatives that others must respect | `decisions/NNNN-*.md` (ADR) |
| A plan for upcoming work | `plans/phases/phase-N-*.md` (tick tasks, append notes) |
| Findings from checking something (data, leakage, code, numbers) | `audits/YYYY-MM-DD-topic.md` |
| A reusable how-to | `guides/` |
| A record that something changed | `../memory/changelog/YYYY-MM-DD.md` (always) |

Docs describe intent and reasoning; code docstrings describe contracts; `memory/` describes history.
Keep each fact in exactly one place and link to it.
