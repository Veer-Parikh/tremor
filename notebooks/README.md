# Notebooks

Exploration and figures only. Any logic worth keeping moves into `src/tremor/` with a test.

- Planned: `01_data_quality.ipynb` (Phase 2), `02_label_exploration.ipynb` (Phase 2: choose the threshold).
- Outputs are stripped on commit by `nbstripout` (pre-commit).
- Load data through `tremor.core.paths.table_path` and DuckDB, never hard-coded paths.
- Name: `NN_short_topic.ipynb`.
