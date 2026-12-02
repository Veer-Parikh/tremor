# Tremor task runner. Every target has a Docker twin (docker-<target>).
# Windows without make: use infra/scripts/tremor.ps1 <target> (same names).
PY      ?= python
ENV_FILE := $(if $(wildcard .env),--env-file .env,)
COMPOSE := docker compose -f infra/docker/compose.yaml $(ENV_FILE)

.DEFAULT_GOAL := help
.PHONY: help install data backfill dq train eval app schedule test test-fast test-leakage lint format typecheck check clean \
        docker-build docker-data docker-train docker-eval docker-app docker-test docker-shell docker-down

CONFIG ?=
LIMIT ?=
END_DATE ?=
CONFIG_ARG := $(if $(CONFIG),--config "$(CONFIG)",)
LIMIT_ARG := $(if $(LIMIT),--limit $(LIMIT),)
END_DATE_ARG := $(if $(END_DATE),--end-date $(END_DATE),)

help: ## Show targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-16s %s\n",$$1,$$2}'

# ------------------------------------------------------------------ local
install: ## Install package + all extras into the active venv
	$(PY) -m pip install -e ".[ingest,ml,app,dev]" && pre-commit install

data: ## Refresh master, map, announcements, prices and print DQ report
	$(PY) -m tremor.cli data $(CONFIG_ARG) $(LIMIT_ARG) $(END_DATE_ARG)

backfill: ## Backfill configured announcements and price history
	$(PY) -m tremor.cli ingest master $(CONFIG_ARG)
	$(PY) -m tremor.cli master map $(CONFIG_ARG)
	$(PY) -m tremor.cli ingest announcements --mode backfill $(CONFIG_ARG)
	$(PY) -m tremor.cli ingest prices --mode backfill $(LIMIT_ARG) $(CONFIG_ARG)
	$(PY) -m tremor.cli dq report $(CONFIG_ARG)

dq: ## Print saved data quality report
	$(PY) -m tremor.cli dq report $(CONFIG_ARG)

train: ## F7-F9: features + walk-forward training
	tremor train

eval: ## F10-F12: calibration, SHAP, ablations, backtest, results.csv
	tremor eval

app: ## F13: Streamlit dashboard (reads saved artifacts only)
	streamlit run app/streamlit_app.py

schedule: ## Run the weekday BSE announcements incremental schedule
	$(PY) -m tremor.ingest.schedule

test: ## Full test suite with coverage
	pytest --cov --cov-report=term-missing

test-fast: ## Fast tests (pre-commit tier)
	pytest -m "not slow and not integration and not network" -q

test-leakage: ## Leakage guards only (N1)
	pytest -m leakage -v

lint: ## Ruff lint
	ruff check src tests app

format: ## Ruff format + autofix
	ruff format src tests app && ruff check --fix src tests app

typecheck: ## mypy strict on src
	mypy src

check: lint typecheck test ## Everything CI runs

clean: ## Remove caches (never touches data/raw)
	rm -rf .pytest_cache .ruff_cache .mypy_cache .coverage htmlcov build dist

# ------------------------------------------------------------------ docker
docker-build: ## Build all images
	$(COMPOSE) --profile pipeline --profile dev build

docker-data: ## make data inside the container
	$(COMPOSE) run --rm pipeline data

docker-train: ## make train inside the container
	$(COMPOSE) run --rm pipeline train

docker-eval: ## make eval inside the container
	$(COMPOSE) run --rm pipeline eval

docker-app: ## Dashboard on http://localhost:8501
	$(COMPOSE) up app

docker-test: ## Lint + typecheck + tests inside the dev image
	$(COMPOSE) run --rm dev make check

docker-shell: ## Interactive shell in the dev image
	$(COMPOSE) run --rm dev bash

docker-down: ## Stop and remove containers
	$(COMPOSE) down
