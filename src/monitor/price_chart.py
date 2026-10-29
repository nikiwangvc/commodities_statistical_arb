"""Price chart rendering with Plotly, using built-in modebar controls."""
from __future__ import annotations

import pandas as pd
import streamlit as st

try:
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots as _make_subplots

    PLOTLY = True
except ImportError:
    PLOTLY = False

from .config import CHART_HEIGHT_PRICE, MAX_BARS_DISPLAY


def render_price_chart(sid: str, monitor_df: pd.DataFrame, assets_map: dict[str, str]) -> None:
    """Render dual-axis price chart with Plotly modebar."""
    # Preprocess: ensure 'date' column and limit to recent bars
    bars = monitor_df.copy()
    if "timestamp" in bars.columns and "date" not in bars.columns:
        bars = bars.rename(columns={"timestamp": "date"})
    if "date" not in bars.columns:
        st.caption("No date column found for price chart.")
        return
    bars["date"] = pd.to_datetime(bars["date"], errors="coerce")
    bars = bars.dropna(subset=["date"]).sort_values("date").tail(MAX_BARS_DISPLAY)

    if "price_a" not in bars.columns or "price_b" not in bars.columns or not PLOTLY:
        return

    pair = assets_map.get(sid, "/").split("/")
    name_a = pair[0] if len(pair) >= 1 else "A"
    name_b = pair[1] if len(pair) >= 2 else "B"

    dates = bars["date"]
    pa = pd.to_numeric(bars["price_a"], errors="coerce")
    pb = pd.to_numeric(bars["price_b"], errors="coerce")
    mask = pa.notna() & pb.notna()

    if not mask.any():
        return

    pfig = _make_subplots(specs=[[{"secondary_y": True}]])
    pfig.add_trace(go.Scatter(
        x=dates[mask], y=pa[mask], name=name_a,
        line=dict(color="#1f77b4", width=1),
        hovertemplate=f"%{{x|%Y-%m-%d}}<br>{name_a}=%{{y:.4f}}<extra></extra>",
    ), secondary_y=False)
    pfig.add_trace(go.Scatter(
        x=dates[mask], y=pb[mask], name=name_b,
        line=dict(color="#d62728", width=1),
        hovertemplate=f"%{{x|%Y-%m-%d}}<br>{name_b}=%{{y:.4f}}<extra></extra>",
    ), secondary_y=True)

    pfig.update_layout(
        height=CHART_HEIGHT_PRICE,
        margin=dict(l=0, r=60, t=4, b=0),
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        xaxis=dict(showgrid=False),
        yaxis=dict(gridcolor="rgba(200,200,200,0.3)", tickfont=dict(color="#1f77b4")),
        yaxis2=dict(gridcolor="rgba(200,200,200,0.3)", tickfont=dict(color="#d62728")),
        plot_bgcolor="white",
        paper_bgcolor="white",
    )

    # Hide modebar entirely
    config = {'displayModeBar': False}
    st.plotly_chart(pfig, width='stretch', config=config)
