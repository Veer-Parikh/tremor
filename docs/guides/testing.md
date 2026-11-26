# Testing guide

Leakage tests matter most: a leaky pipeline produces impressive numbers that mean nothing, and
ordinary unit tests will not catch it.

## Layout and markers

| Folder / marker | Contents | Runs in |
| --- | --- | --- |
| `tests/unit/` | Pure, fast tests (no marker) | pre-commit, CI |
| `tests/leakage/` · `@pytest.mark.leakage` | Look-ahead guards, split invariants, canary | pre-commit, CI, `make test-leakage` |
| `tests/integration/` · `@pytest.mark.integration` | CLI / pipeline end-to-end on fixtures | CI, `make test` |
| `@pytest.mark.slow` | Anything > ~5 s | CI, `make test` |
| `@pytest.mark.network` | Real HTTP (manual only) | never in CI; sockets are blocked otherwise |

Fixtures: `tests/conftest.py` provides `cfg` (a valid config with all paths in `tmp_path`) and an
autouse socket guard. Small datasets live in `tests/fixtures/`.

## Strategy by layer (from the spec)

| Layer | What is tested | Example check |
| --- | --- | --- |
| Data | Schema, uniqueness, null timestamps, price sanity, corporate actions | No two rows share an announcement id; a known split leaves the adjusted series smooth |
| Alignment & labels | First-tradable-day rule, abnormal-return maths | 15:29 → same day, 15:31 → next; three hand-computed returns match |
| Leakage | Features and splits never see the future | Delete prices after `t0` → features unchanged; canary built from the 5-day return must trip the test |
| Models | From-scratch correctness | Scratch tree ≈ sklearn on a toy set; boosting loss falls each round; shuffled labels ≈ majority |
| Evaluation | Metrics, calibration, backtest maths | Calibrated synthetic data → expected Brier; zero-cost backtest = hand-computed |
| Pipeline | End-to-end on a tiny fixture | 20 announcements through `data train eval` in seconds; second run → identical hashes |
| Frontend | Pages load and degrade safely | AppTest renders each page from fixtures; empty data shows a message |
| Acceptance | The project's claim holds | Walk-forward PR-AUC beats majority, or the write-up explains why not |

## Workflow

- Each phase ships with **skipped placeholder tests** naming its acceptance checks. Remove the
  `skip`, watch it fail, implement, go green. Never delete a placeholder to make the suite pass.
- Run fast tests on every commit (pre-commit); run the pipeline and acceptance tests before marking a phase done.
- Coverage is reported, not gated; prioritise leakage and maths tests over line coverage.
