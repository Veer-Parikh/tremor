# ADR-0008: Docker for reproducible runs; infra lives in `infra/`

- **Status:** Accepted
- **Date:** 2026-11-26
- **Deciders:** project owner
- **Related:** AGENTS.md

## Context

The project must run identically on Windows laptops, other machines and CI; `make` is not available on every host.

## Decision

A multi-stage Dockerfile (`base`, `runtime`, `app`, `dev`) and a compose file live in `infra/docker/`. Data, artifacts, reports and logs are bind-mounted, never baked into images. The dashboard mounts artifacts read-only. `Makefile` and `infra/scripts/tremor.ps1` expose identical target names. Local venv remains supported.

## Consequences

Two ways to run must be kept in sync: when adding a Make target, add the PowerShell twin.
