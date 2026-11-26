# CI

Workflow: `.github/workflows/ci.yml` (GitHub requires that location).

| Job | Runs | Blocks merge |
| --- | --- | --- |
| `quality` | `ruff check`, `ruff format --check`, `mypy src` | yes |
| `test` | `pytest -m "not network" --cov` | yes |
| `docker` | `docker compose build` for all targets | yes |

Never run `network`-marked tests in CI (N7). Before each phase is marked done, also run the
pipeline and acceptance tests locally (`make check`, then the phase's exit criteria).
