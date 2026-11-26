#!/usr/bin/env bash
# One-time local setup (macOS/Linux/WSL/Git Bash). Windows PowerShell: bootstrap.ps1
set -euo pipefail
cd "$(dirname "$0")/../.."

PY=${PY:-python3.11}
command -v "$PY" >/dev/null || PY=python

"$PY" -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate 2>/dev/null || source .venv/Scripts/activate
python -m pip install --upgrade pip
python -m pip install -e ".[ingest,ml,app,dev]"
[ -f .env ] || cp .env.example .env
if [ -d .git ]; then pre-commit install; else echo "No git repo yet: run 'git init' then 'pre-commit install'"; fi
pytest -m "not slow and not integration and not network" -q
echo "Bootstrap complete. Activate with: source .venv/bin/activate"
