# Dashboard pages (Phase 7)

Streamlit multipage convention: files here are picked up automatically, ordered by prefix.

| File (planned) | Shows | Reads |
| --- | --- | --- |
| `1_Overview.py` | Headline numbers, walk-forward vs random-split gap | `reports/results.csv` |
| `2_Announcement_Explorer.py` | Filter by symbol/date/category; score + top SHAP features | `artifacts/scored_events.parquet`, `artifacts/shap_values.parquet` |
| `3_Model_Report.py` | Results table, calibration plot, ablations | `reports/*.csv`, `reports/figures/` |
| `4_Backtest.py` | Equity curve, trade table | `artifacts/backtest/*.parquet` |

Every page must handle missing artifacts with `st.info(...)` and is tested with `streamlit.testing.v1.AppTest`.
