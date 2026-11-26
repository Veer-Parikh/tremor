# syntax=docker/dockerfile:1.7
# Multi-stage image for Tremor. Build context is the repo root:
#   docker compose -f infra/docker/compose.yaml build
#
# Stages
#   base     -> python + system libs + core deps (cached layer)
#   runtime  -> pipeline image: `tremor data|train|eval`
#   app      -> Streamlit dashboard (read-only over artifacts)
#   dev      -> runtime + dev tools (pytest, ruff, mypy, make) for tests/CI

ARG PYTHON_VERSION=3.11

# ------------------------------------------------------------------ base
FROM python:${PYTHON_VERSION}-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=Asia/Kolkata \
    TREMOR_LOG_FORMAT=json

RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential libgomp1 tzdata curl \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 1000 tremor && useradd --uid 1000 --gid tremor --create-home tremor
WORKDIR /workspace

# Install dependencies first (layer cache): copy only metadata + a stub package.
COPY pyproject.toml README.md ./
RUN mkdir -p src/tremor && echo '__version__ = "0.0.0"' > src/tremor/__init__.py

# ------------------------------------------------------------------ runtime
FROM base AS runtime
ARG INSTALL_EMBEDDINGS=false
# Phase 4 enables embeddings: --build-arg INSTALL_EMBEDDINGS=true (CPU-only torch, N5)
RUN pip install -e ".[ingest,ml]" \
 && if [ "$INSTALL_EMBEDDINGS" = "true" ]; then \
      pip install torch --index-url https://download.pytorch.org/whl/cpu \
      && pip install -e ".[embeddings]"; \
    fi
COPY src ./src
COPY config ./config
COPY infra/docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh \
 && mkdir -p data artifacts reports/figures logs \
 && chown -R tremor:tremor /workspace
USER tremor
ENTRYPOINT ["entrypoint.sh"]
CMD ["--help"]

# ------------------------------------------------------------------ app
FROM base AS app
RUN pip install -e ".[app,ml]"
COPY src ./src
COPY config ./config
COPY app ./app
RUN chown -R tremor:tremor /workspace
USER tremor
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD curl -fsS http://localhost:8501/_stcore/health || exit 1
CMD ["streamlit", "run", "app/streamlit_app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]

# ------------------------------------------------------------------ dev
FROM runtime AS dev
USER root
RUN apt-get update && apt-get install -y --no-install-recommends make git \
 && rm -rf /var/lib/apt/lists/* \
 && pip install -e ".[ingest,ml,app,dev]"
USER tremor
ENTRYPOINT []
CMD ["bash"]
