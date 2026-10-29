"""Z-score chart rendering with Plotly, using built-in modebar controls."""
from __future__ import annotations

import pandas as pd
import streamlit as st

try:
    import plotly.graph_objects as go

    PLOTLY = True
except ImportError:
    PLOTLY = False

from .config import ROOT, CHART_HEIGHT_ZSCORE, MAX_BARS_DISPLAY
from .utils import label, safe_float, load_backtest_params
from .data_loader import UNIVERSE, MON_DIR, load_zscore_json


def render_zscore_chart(
    sid: str, monitor_df: pd.DataFrame, signals_df: pd.DataFrame, assets_map: dict[str, str], johansen_ok: bool | None = None
) -> None:
    """Render an interactive z-score chart with thresholds and signal markers."""
    chart_label = label(sid, assets_map)

    # Load JSON sidecar if available
    jdata = load_zscore_json(sid)

    # Prepare dataframe
    if jdata and jdata.get("bars"):
        bars = pd.DataFrame(jdata["bars"])
        bars["date"] = pd.to_datetime(bars["date"], errors="coerce")
        signals = jdata.get("signals", [])
    else:
        bars = monitor_df.dropna(subset=["zscore"]).copy() if not monitor_df.empty and "zscore" in monitor_df.columns else pd.DataFrame()
        if "timestamp" in bars.columns:
            bars = bars.rename(columns={"timestamp": "date"})
        bars["date"] = pd.to_datetime(bars.get("date", pd.Series(dtype="datetime64[ns]")), errors="coerce")
        signals = []

    bars = bars.dropna(subset=["date"]).sort_values("date").tail(MAX_BARS_DISPLAY)

    # Title colour based on johansen status
    title_color = {True: "green", False: "gray"}.get(johansen_ok, "inherit")
    st.markdown(f'<span style="color:{title_color};font-weight:bold">{chart_label}</span>', unsafe_allow_html=True)

    if bars.empty:
        st.caption("No z-score data yet.")
        return

    # Extract latest params
    last = bars.iloc[-1]
    b = last.get("beta", last.get("params_beta", ""))
    mu = last.get("mu", last.get("params_mu", ""))
    sig = last.get("sigma", last.get("params_sigma", ""))
    z = last.get("zscore", "")

    if jdata and jdata.get("params"):
        p = jdata["params"]
        b = p.get("beta", b)
        mu = p.get("mu", mu)
        sig = p.get("sigma", sig)

    in_pos = bool(last.get("in_position", 0))

    # Format parameter text with 4 decimal places
    try:
        param_txt = f"β={safe_float(b):.4f}  μ={safe_float(mu):.4f}  σ={safe_float(sig):.4f}  z={safe_float(z):.4f}"
    except (TypeError, ValueError):
        param_txt = ""
    st.caption(param_txt + ("  🟢 IN POSITION" if in_pos else "  ⚪ FLAT"))

    if not PLOTLY:
        # Fallback: plain st.line_chart when plotly is absent
        st.line_chart(bars.set_index("date")["zscore"], height=CHART_HEIGHT_ZSCORE, width='stretch')
        st.caption("Install plotly for interactive chart with thresholds and markers.")
        return

    # ── entry/exit thresholds from config ─────────────────────────────────
    entry_z, exit_z, stop_z = 2.0, 0.0, 6.0
    try:
        bp = load_backtest_params(UNIVERSE, ROOT)
        entry_z = float(bp.get("entry_z", entry_z))
        exit_z = float(bp.get("exit_z", exit_z))
        stop_z = float(bp.get("stop_loss_z", stop_z))
    except Exception:
        pass

    dates = bars["date"]
    z_vals = bars["zscore"].astype(float)

    fig = go.Figure()

    # ── in-position shading ────────────────────────────────────────────────
    if "in_position" in bars.columns:
        in_pos_col = bars["in_position"].astype(int)
        seg_start = None
        seg_dir = 0
        for i, (ts, ip) in enumerate(zip(dates, in_pos_col)):
            if ip and seg_start is None:
                seg_start = ts
                seg_dir = int(z_vals.iloc[i] >= 0)
            elif not ip and seg_start is not None:
                color = "rgba(0,180,0,0.10)" if seg_dir >= 0 else "rgba(180,0,0,0.10)"
                fig.add_vrect(x0=seg_start, x1=ts, fillcolor=color, line_width=0, layer="below")
                seg_start = None
        if seg_start is not None:
            color = "rgba(0,180,0,0.10)" if seg_dir >= 0 else "rgba(180,0,0,0.10)"
            fig.add_vrect(x0=seg_start, x1=dates.iloc[-1], fillcolor=color, line_width=0, layer="below")

    # ── z-score line ───────────────────────────────────────────────────────
    fig.add_trace(go.Scatter(
        x=dates, y=z_vals,
        mode="lines",
        line=dict(color="#1f77b4", width=1.5),
        name="z-score",
        hovertemplate="%{x|%Y-%m-%d}<br>z=%{y:.3f}<extra></extra>",
    ))

    # ── threshold lines ────────────────────────────────────────────────────
    threshold_style = dict(dash="dash", width=1)
    for level, color, name in (
        (entry_z, "green", f"+{entry_z} entry"),
        (-entry_z, "green", f"−{entry_z} entry"),
        (exit_z, "grey", f"{exit_z} exit"),
        (stop_z, "red", f"+{stop_z} stop"),
        (-stop_z, "red", f"−{stop_z} stop"),
    ):
        fig.add_hline(y=level, line=dict(color=color, **threshold_style),
                      annotation_text=name, annotation_position="right",
                      annotation_font_size=9)

    # ── signal markers ─────────────────────────────────────────────────────
    marker_rows = signals if signals else (
        signals_df[signals_df["strategy_id"].str.contains(sid, na=False)].to_dict("records")
        if not signals_df.empty and "strategy_id" in signals_df.columns else []
    )

    entry_dates, entry_z_vals, entry_text = [], [], []
    exit_dates, exit_z_vals, exit_text = [], [], []

    for row in marker_rows:
        raw_date = row.get("date") or row.get("created_at", "")[:10]
        try:
            mdate = pd.Timestamp(raw_date)
        except Exception:
            continue
        mz = row.get("z") or row.get("z_at_signal")
        try:
            mz = float(mz) if mz is not None else 0.0
        except (TypeError, ValueError):
            mz = 0.0
        reason = str(row.get("reason", "") or "")
        status = str(row.get("status", "") or "")
        tip = f"{raw_date}<br>z={mz:.3f}<br>{status} {reason}"
        if "entry" in reason.lower():
            entry_dates.append(mdate)
            entry_z_vals.append(mz)
            entry_text.append(tip)
        else:
            exit_dates.append(mdate)
            exit_z_vals.append(mz)
            exit_text.append(tip)

    if entry_dates:
        fig.add_trace(go.Scatter(
            x=entry_dates, y=entry_z_vals, mode="markers",
            marker=dict(symbol="triangle-up", size=10, color="green"),
            name="Entry", hovertemplate="%{customdata}<extra></extra>",
            customdata=entry_text,
        ))
    if exit_dates:
        fig.add_trace(go.Scatter(
            x=exit_dates, y=exit_z_vals, mode="markers",
            marker=dict(symbol="x", size=10, color="crimson"),
            name="Exit", hovertemplate="%{customdata}<extra></extra>",
            customdata=exit_text,
        ))

    fig.update_layout(
        height=CHART_HEIGHT_ZSCORE,
        margin=dict(l=0, r=60, t=10, b=0),
        showlegend=False,
        xaxis=dict(showgrid=False),
        yaxis=dict(zeroline=True, zerolinecolor="lightgrey", gridcolor="rgba(200,200,200,0.3)"),
        plot_bgcolor="white",
        paper_bgcolor="white",
    )
    # Hide modebar entirely
    config = {'displayModeBar': False}
    st.plotly_chart(fig, width='stretch', config=config)
