"""Live trading monitor dashboard (Streamlit) — Refactored.

Reads from monitor CSVs and the SQLite state store produced by live_multi.py.
No live exchange connection is required — all data comes from local files.

Launch
------
    streamlit run src/monitor/dashboard.py -- --type crypto
    streamlit run src/monitor/dashboard.py -- --type future

The ``--type`` argument selects which data directory and state DB to read.
Defaults to ``crypto`` when omitted.
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

# ── Initialisation ─────────────────────────────────────────────────────────────

# Add project root to sys.path for absolute imports
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Absolute imports (work when run as a script)
from src.monitor import data_loader
from src.monitor.utils import add_project_root, strategy_ids
from src.monitor.data_loader import load_assets_map, load_estimation, load_signals, load_monitor
from src.monitor.ui_components import render_header, render_nav_chart, render_estimation_table, render_positions_table, render_twap_table, render_signals_table, render_roll_history
from src.monitor.chart_utils import render_zscore_chart
from src.monitor.price_chart import render_price_chart

# Configure page
st.set_page_config(
    page_title="StatsArb Live Monitor",
    page_icon="📈",
    layout="wide",
)

# Ensure project root is on PYTHONPATH (redundant but safe)
add_project_root()

# Initialise data paths from CLI args
data_loader.init_paths()

# Convenience aliases
UNIVERSE = data_loader.UNIVERSE
MON_DIR = data_loader.MON_DIR
DB_PATH = data_loader.DB_PATH

# ── Sidebar & Header ────────────────────────────────────────────────────────────

refresh_sec = render_header(UNIVERSE, MON_DIR, DB_PATH)

# ── Row 1: Portfolio NAV ────────────────────────────────────────────────────────

st.subheader("Portfolio NAV")
render_nav_chart()
st.divider()

# ── Row 2: Parameters table ────────────────────────────────────────────────────

render_estimation_table()
st.divider()

# ── Row 3: Per-pair z-score + price charts ────────────────────────────────────

st.subheader("Z-Score Charts (last 120 bars)")

sids = strategy_ids(MON_DIR)
if not sids:
    st.info("No monitor CSVs found.  Strategies will create them on first bar.")
else:
    assets_map = load_assets_map(UNIVERSE, ROOT)
    est_df = load_estimation()
    johansen_map = {}
    if not est_df.empty and "strategy_id" in est_df.columns and "johansen_ok" in est_df.columns:
        johansen_map = dict(zip(est_df["strategy_id"], est_df["johansen_ok"].astype(bool)))

    sig_df = load_signals()
    cols = st.columns(min(len(sids), 3))

    for i, sid in enumerate(sids):
        mon_df = load_monitor(sid)
        with cols[i % len(cols)]:
            # Anchor for scrolling — must be inside the column container
            st.markdown(f'<div id="chart-{sid}"></div>', unsafe_allow_html=True)
            render_zscore_chart(sid, mon_df, sig_df, assets_map, johansen_ok=johansen_map.get(sid))
            render_price_chart(sid, mon_df, assets_map)

st.divider()

# ── Row 4: Open positions ──────────────────────────────────────────────────────

render_positions_table()
st.divider()

# ── Row 5: Active TWAP executions ──────────────────────────────────────────────

render_twap_table()
st.divider()

# ── Row 6: Recent signals ──────────────────────────────────────────────────────

render_signals_table()
st.divider()

# ── Row 7: Roll history (futures only) ────────────────────────────────────────

render_roll_history()
st.divider()

# ── Auto-refresh ────────────────────────────────────────────────────────────────

import time as _time
_time.sleep(refresh_sec)
st.rerun()
