"""Tremor dashboard (Phase 7, F13).

Contract: reads saved artifacts only (reports/, artifacts/). Makes no network calls
and trains nothing. Must render a friendly message when artifacts are missing.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

REPORTS = Path("reports")

st.set_page_config(page_title="Tremor", layout="wide")
st.title("Tremor")
st.caption("Probability that a corporate announcement triggers an abnormal move (1d / 5d).")

results = REPORTS / "results.csv"
if not results.exists():
    st.info("No results yet. Run `make eval` (or `make docker-eval`) first.")
else:
    import pandas as pd

    st.subheader("Results")
    st.dataframe(pd.read_csv(results), use_container_width=True)

st.sidebar.markdown("Pages (Phase 7): Overview · Announcement explorer · Model report · Backtest")
