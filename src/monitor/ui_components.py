"""UI components for the dashboard (tables, cards, layouts)."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from .config import ROOT, NAV_CHART_HEIGHT, CHART_HEIGHT_ZSCORE
from .utils import label, safe_float
from . import data_loader as _dl
from .data_loader import load_nav, load_estimation, load_last_bar_dates, load_assets_map


def render_header(universe: str, monitor_dir: Path, db_path: Path) -> None:
    """Render page header and sidebar controls."""
    st.title(f"StatsArb Live Monitor — {universe.upper()}")
    st.caption(f"Data directory: `{monitor_dir}`  |  DB: `{db_path}`")

    with st.sidebar:
        st.header("Settings")
        refresh_sec = st.number_input(
            "Auto-refresh (seconds)", min_value=5, max_value=300, value=30, step=5
        )
        st.divider()
        st.write(f"**Universe:** {universe}")
        st.write(f"**DB exists:** {db_path.exists()}")
        st.write(f"**Now (UTC):** {datetime.now(timezone.utc).strftime('%H:%M:%S')}")
        return refresh_sec


def render_nav_chart() -> None:
    """Render portfolio NAV chart with latest metrics."""
    nav_df = load_nav()
    if nav_df.empty:
        st.info("No portfolio_nav.csv found yet.")
        return

    col_left, col2, col3 = st.columns(3)
    latest = nav_df.iloc[-1]
    col_left.metric("Latest NAV", f"${latest['nav']:,.0f}")
    col2.metric("Open tranches", int(latest.get("open_tranches", 0)))
    nav_start = nav_df["nav"].iloc[0] if len(nav_df) > 1 else latest["nav"]
    col3.metric("Total P&L", f"${latest['nav'] - nav_start:,.0f}")

    st.line_chart(nav_df.set_index("timestamp_utc")["nav"], height=NAV_CHART_HEIGHT, width='stretch')


def render_estimation_table() -> None:
    """Render estimation parameters table with clickable strategy links."""
    st.subheader("Estimation Parameters (β / μ / σ)")
    est_df = load_estimation()
    if est_df.empty:
        st.info("No estimation state found.")
        return

    assets_map = load_assets_map(_dl.UNIVERSE, ROOT)
    last_bar_map = load_last_bar_dates()

    # Prepare display dataframe with 4 decimal places
    disp = est_df[["strategy_id", "beta", "mu", "sigma", "current_halflife", "johansen_ok", "bar_count", "updated_at", "last_z_score"]].copy()
    disp["last_bar"] = est_df["strategy_id"].map(last_bar_map).fillna("")
    disp["johansen_ok"] = disp["johansen_ok"].apply(lambda x: "✓" if x else "✗")
    disp["strategy_id"] = disp["strategy_id"].apply(lambda s: label(s, assets_map))
    # Format to 4 decimal places
    disp["beta"] = disp["beta"].apply(lambda x: f"{x:.4f}" if pd.notnull(x) else "")
    disp["mu"] = disp["mu"].apply(lambda x: f"{x:.4f}" if pd.notnull(x) else "")
    disp["sigma"] = disp["sigma"].apply(lambda x: f"{x:.4f}" if pd.notnull(x) else "")
    disp["current_halflife"] = disp["current_halflife"].apply(lambda x: f"{x:.2f}" if pd.notnull(x) else "")
    disp["last_z_score"] = disp["last_z_score"].apply(lambda x: f"{x:.4f}" if pd.notnull(x) else "")

    disp = disp.rename(columns={
        "strategy_id": "Strategy",
        "beta": "β",
        "mu": "μ",
        "sigma": "σ",
        "johansen_ok": "Johansen",
        "bar_count": "Bars",
        "updated_at": "Updated",
        "last_bar": "Last Bar",
        "last_z_score": "Last Z",
    })

    # Build HTML table with clickable strategy links
    raw_sids = est_df["strategy_id"].tolist()
    html = """
    <style>
    .est-table { border-collapse: collapse; width: 100%; font-family: sans-serif; font-size: 0.9em; }
    .est-table th, .est-table td { border: 1px solid #ddd; padding: 6px 8px; text-align: right; }
    .est-table th { background-color: #f2f2f2; text-align: left; font-weight: bold; }
    .est-table tr:hover { background-color: #f5f5f5; cursor: pointer; }
    .est-table a { text-decoration: none; color: #1f77b4; }
    .est-table a:hover { text-decoration: underline; }
    </style>
    <table class="est-table">
      <thead>
        <tr>
          <th>Strategy</th><th>β</th><th>μ</th><th>σ</th><th>Johansen</th><th>Bars</th><th>Updated</th><th>Last Bar</th><th>Last Z</th>
        </tr>
      </thead>
      <tbody>
    """
    for (_, row), raw_sid in zip(disp.iterrows(), raw_sids):
        link = f'<a href="#chart-{raw_sid}">{row["Strategy"]}</a>'
        html += f"<tr><td>{link}</td><td>{row['β']}</td><td>{row['μ']}</td><td>{row['σ']}</td><td>{row['Johansen']}</td><td>{row['Bars']}</td><td>{row['Updated']}</td><td>{row['Last Bar']}</td><td>{row['Last Z']}</td></tr>"
    html += "</tbody></table>"
    st.markdown(html, unsafe_allow_html=True)


def render_positions_table() -> None:
    """Render open positions table."""
    from .data_loader import load_positions

    st.subheader("Open Positions")
    pos_df = load_positions()
    if pos_df.empty:
        st.info("No open positions.")
    else:
        st.dataframe(pos_df, width='stretch', hide_index=True)


def render_twap_table() -> None:
    """Render active TWAP executions table."""
    from .data_loader import load_active_twaps

    st.subheader("Active TWAP Executions")
    twap_df = load_active_twaps()
    if twap_df.empty:
        st.info("No active TWAP executions.")
        return

    assets_map_t = load_assets_map(_dl.UNIVERSE, ROOT)
    if "strategy_id" in twap_df.columns:
        twap_df["strategy_id"] = twap_df["strategy_id"].apply(lambda s: label(s, assets_map_t))
    twap_df["progress"] = twap_df.apply(
        lambda r: f"{int(r['slices_done'])}/{int(r['n_slices'])}", axis=1
    )
    st.dataframe(
        twap_df[["strategy_id", "leg", "asset", "side", "mode", "task_type",
                 "progress", "executed_qty", "total_qty", "next_slice_at"]],
        width='stretch', hide_index=True,
    )


def render_signals_table() -> None:
    """Render recent signals table."""
    from .data_loader import load_signals

    st.subheader("Recent Signals (last 200)")
    sig_df = load_signals()
    if sig_df.empty:
        st.info("No signals recorded yet.")
        return

    def _status_icon(s: str) -> str:
        return {
            "executing": "🔵",
            "completed": "✅",
            "done": "✅",
            "failed": "❌",
            "cancelled": "🚫",
            "scheduled": "🟡",
            "generated": "⬜",
        }.get(s, s)

    assets_map = load_assets_map(_dl.UNIVERSE, ROOT)
    sig_df["status"] = sig_df["status"].apply(_status_icon)
    if "strategy_id" in sig_df.columns:
        sig_df["strategy_id"] = sig_df["strategy_id"].apply(lambda s: label(s, assets_map))
    st.dataframe(sig_df, width='stretch', hide_index=True)


def render_roll_history() -> None:
    """Render contract roll history (futures only)."""
    from .data_loader import load_roll_history

    if _dl.UNIVERSE != "future":
        return

    st.subheader("Contract Roll History")
    roll_df = load_roll_history()
    if roll_df.empty:
        st.info("No roll history recorded yet.")
    else:
        st.dataframe(roll_df, width='stretch', hide_index=True)
