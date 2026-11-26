#!/usr/bin/env bash
# Pipeline container entrypoint: forwards arguments to the `tremor` CLI.
#   docker compose run --rm pipeline data|train|eval|info
set -euo pipefail

mkdir -p data/raw data/interim data/processed artifacts reports/figures logs
exec tremor "$@"
