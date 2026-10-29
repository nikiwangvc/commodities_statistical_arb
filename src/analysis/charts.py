"""Chart generation for the NautilusTrader WFA backtester.

Produces a 3-panel PNG per lag:
  Panel 1 – Dual-axis close prices (P_A left, P_B right)
  Panel 2 – Z-score with ±entry_z / ±exit_z threshold lines,
             OOS window shading, and entry / exit / stop markers
  Panel 3 – Equity curve normalised to 100
"""
from __future__ import annotations

import os
from typing import Optional

import matplotlib
matplotlib.use("Agg")   # headless – no display required
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.patches as mpatches
import numpy as np
import pandas as pd


# ──────────────────────────────────────────────────────────── colour palette ──

_LONG_COLOR   = "#2196F3"   # blue
_SHORT_COLOR  = "#F44336"   # red
_EXIT_COLOR   = "#4CAF50"   # green
_STOP_COLOR   = "#FF9800"   # orange
_IS_ALPHA     = 0.07        # IS window shading opacity
_OOS_ALPHA    = 0.04        # OOS window shading opacity


# ──────────────────────────────────────────────────────────── helpers ──

def _signal_rows(signals: list[dict], action: str) -> tuple[list, list]:
    """Return (dates, z-score values) for signals matching *action*."""
    rows = [s for s in signals if s["action"] == action]
    return (
        [r["date"] for r in rows],
        [r.get("z", float("nan")) for r in rows],
    )


def _shade_windows(
    ax:            plt.Axes,
    dates:         pd.DatetimeIndex,
    in_sample:     int,
    out_of_sample: int,
) -> None:
    """Draw alternating IS / OOS background shading."""
    if len(dates) <= in_sample:
        return
    total = len(dates)
    oos_start = in_sample
    while oos_start < total:
        oos_end = min(oos_start + out_of_sample, total)
        ax.axvspan(
            dates[oos_start], dates[min(oos_end - 1, total - 1)],
            alpha=_OOS_ALPHA, color="#00BCD4", linewidth=0,
        )
        oos_start = oos_end


# ──────────────────────────────────────────────────────────── main function ──

def plot_wfa_lag(
    lag_name:      str,
    asset_a:       str,
    asset_b:       str,
    dates:         list,
    prices_a:      list,
    prices_b:      list,
    zscores:       list,
    equity:        list,
    signals:       list[dict],
    output_dir:    str,
    initial_cash:  float = 100_000.0,
    in_sample:     int   = 500,
    out_of_sample: int   = 50,
    entry_z:       float = 2.5,
    exit_z:        float = 0.5,
) -> str:
    """Generate a 3-panel PNG and return the saved file path."""
    dt       = pd.to_datetime(dates)
    s_pa     = pd.Series(prices_a, index=dt).dropna()
    s_pb     = pd.Series(prices_b, index=dt).dropna()
    s_z      = pd.Series(zscores,  index=dt)
    s_eq     = pd.Series(equity,   index=dt)
    norm_eq  = s_eq / initial_cash * 100.0

    # ── drawdown series ──────────────────────────────────────────────────
    roll_max = norm_eq.expanding().max()
    dd_pct   = (norm_eq - roll_max) / roll_max * 100.0   # negative values
    max_dd   = float(dd_pct.min())

    # ── figure layout ────────────────────────────────────────────────────
    fig, axes = plt.subplots(
        4, 1,
        figsize=(14, 14),
        sharex=True,
        gridspec_kw={"height_ratios": [2, 2, 1.5, 1]},
    )
    fig.subplots_adjust(hspace=0.08)
    title = f"{lag_name}  —  {asset_a} / {asset_b}  (WFA)"
    fig.suptitle(title, fontsize=13, fontweight="bold", y=0.98)

    date_fmt = mdates.DateFormatter("%Y-%m")
    for ax in axes:
        ax.xaxis.set_major_formatter(date_fmt)
        ax.tick_params(axis="x", labelrotation=30, labelsize=7)

    # ── Panel 1: dual-axis price ─────────────────────────────────────────
    ax1 = axes[0]
    ax1r = ax1.twinx()

    color_a, color_b = "#0D47A1", "#B71C1C"
    ax1.plot(s_pa.index, s_pa.values, color=color_a, linewidth=1.0, label=asset_a)
    ax1r.plot(s_pb.index, s_pb.values, color=color_b, linewidth=1.0,
              linestyle="--", label=asset_b)

    ax1.set_ylabel(f"{asset_a} price", color=color_a, fontsize=9)
    ax1r.set_ylabel(f"{asset_b} price", color=color_b, fontsize=9)
    ax1.tick_params(axis="y", colors=color_a)
    ax1r.tick_params(axis="y", colors=color_b)

    lines_a, labs_a = ax1.get_legend_handles_labels()
    lines_b, labs_b = ax1r.get_legend_handles_labels()
    ax1.legend(lines_a + lines_b, labs_a + labs_b, loc="upper left", fontsize=8)
    ax1.set_title("Close Prices", fontsize=9, loc="left")

    # ── Panel 2: z-score with threshold lines & signals ──────────────────
    ax2 = axes[1]

    valid_z = s_z.dropna()
    if len(valid_z) > 0:
        ax2.plot(valid_z.index, valid_z.values,
                 color="#546E7A", linewidth=0.8, label="z-score")

    # Fixed threshold lines (z-score space is always ±entry_z / ±exit_z)
    ax2.axhline( 0,        color="#9E9E9E", linewidth=0.7, linestyle="--")
    ax2.axhline( entry_z,  color=_SHORT_COLOR, linewidth=0.8, linestyle=":",
                 label=f"+entry_z ({entry_z})")
    ax2.axhline(-entry_z,  color=_LONG_COLOR,  linewidth=0.8, linestyle=":",
                 label=f"-entry_z ({entry_z})")
    ax2.axhline( exit_z,   color=_EXIT_COLOR,  linewidth=0.6, linestyle="-.",
                 label=f"+exit_z ({exit_z})")
    ax2.axhline(-exit_z,   color=_EXIT_COLOR,  linewidth=0.6, linestyle="-.")

    # OOS shading
    _shade_windows(ax2, dt, in_sample, out_of_sample)

    # Entry / exit markers on the z-score
    for action, color, marker, ms in [
        ("long_spread",  _LONG_COLOR,  "^", 6),
        ("short_spread", _SHORT_COLOR, "v", 6),
        ("exit",         _EXIT_COLOR,  "x", 5),
        ("stop_loss",    _STOP_COLOR,  "D", 5),
    ]:
        dd, vv = _signal_rows(signals, action)
        if dd:
            ax2.scatter(pd.to_datetime(dd), vv,
                        color=color, marker=marker, s=ms**2,
                        zorder=5, label=action)

    ax2.set_ylabel("Z-score", fontsize=9)
    ax2.legend(fontsize=7, loc="upper left", ncol=2)
    ax2.set_title("Z-Score  (shaded = OOS windows)", fontsize=9, loc="left")

    # ── Panel 3: equity curve ────────────────────────────────────────────
    ax3 = axes[2]
    ax3.plot(norm_eq.index, norm_eq.values, color="#1B5E20", linewidth=1.2)
    ax3.axhline(100.0, color="#9E9E9E", linewidth=0.6, linestyle="--")
    ax3.fill_between(norm_eq.index, 100.0, norm_eq.values,
                     where=norm_eq.values >= 100.0,
                     interpolate=True, alpha=0.15, color="#4CAF50")
    ax3.fill_between(norm_eq.index, 100.0, norm_eq.values,
                     where=norm_eq.values < 100.0,
                     interpolate=True, alpha=0.15, color="#F44336")

    ax3.set_ylabel("Equity (norm. 100)", fontsize=9)
    ax3.set_title("Portfolio Equity", fontsize=9, loc="left")

    # ── Panel 4: drawdown ────────────────────────────────────────────────
    ax4 = axes[3]
    ax4.fill_between(dd_pct.index, dd_pct.values, 0.0,
                     alpha=0.55, color="#F44336")
    ax4.plot(dd_pct.index, dd_pct.values, color="#B71C1C", linewidth=0.8)
    ax4.axhline(0.0, color="#9E9E9E", linewidth=0.6, linestyle="--")
    ax4.set_ylabel("Drawdown (%)", fontsize=9)
    ax4.set_title(f"Drawdown  (Max = {max_dd:.1f}%)", fontsize=9, loc="left")

    # ── save ─────────────────────────────────────────────────────────────
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, f"{lag_name}_wfa.png")
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ──────────────────────────────────────────────── portfolio equity chart ──

def plot_portfolio_equity(
    equity:       pd.Series,
    output_dir:   str,
    initial_cash: float = 100_000.0,
    port_lags:    list  = None,
) -> str:
    """Two-panel chart: normalised equity + drawdown for the combined portfolio."""
    eq = equity.dropna()
    if len(eq) < 2:
        return ""

    norm_eq  = eq / eq.iloc[0] * 100.0
    roll_max = norm_eq.expanding().max()
    dd_pct   = (norm_eq - roll_max) / roll_max * 100.0
    max_dd   = float(dd_pct.min())

    n_lags = len(port_lags) if port_lags else "?"
    title  = f"Portfolio  ({n_lags} lags)  —  WFA"

    fig, (ax1, ax2) = plt.subplots(
        2, 1,
        figsize=(14, 7),
        sharex=True,
        gridspec_kw={"height_ratios": [2, 1]},
    )
    fig.subplots_adjust(hspace=0.08)
    fig.suptitle(title, fontsize=13, fontweight="bold", y=0.98)

    date_fmt = mdates.DateFormatter("%Y-%m")
    for ax in (ax1, ax2):
        ax.xaxis.set_major_formatter(date_fmt)
        ax.tick_params(axis="x", labelrotation=30, labelsize=7)

    # equity
    ax1.plot(norm_eq.index, norm_eq.values, color="#1B5E20", linewidth=1.4)
    ax1.axhline(100.0, color="#9E9E9E", linewidth=0.6, linestyle="--")
    ax1.fill_between(norm_eq.index, 100.0, norm_eq.values,
                     where=norm_eq.values >= 100.0, interpolate=True,
                     alpha=0.15, color="#4CAF50")
    ax1.fill_between(norm_eq.index, 100.0, norm_eq.values,
                     where=norm_eq.values < 100.0, interpolate=True,
                     alpha=0.15, color="#F44336")
    ax1.set_ylabel("Equity (norm. 100)", fontsize=9)
    ax1.set_title("Portfolio Equity", fontsize=9, loc="left")

    # drawdown
    ax2.fill_between(dd_pct.index, dd_pct.values, 0.0, alpha=0.55, color="#F44336")
    ax2.plot(dd_pct.index, dd_pct.values, color="#B71C1C", linewidth=0.8)
    ax2.axhline(0.0, color="#9E9E9E", linewidth=0.6, linestyle="--")
    ax2.set_ylabel("Drawdown (%)", fontsize=9)
    ax2.set_title(f"Drawdown  (Max = {max_dd:.1f}%)", fontsize=9, loc="left")

    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "portfolio_equity.png")
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path


# ───────────────────────────────────────────────────────── plot_portfolio ──

def plot_portfolio(
    equity:       pd.Series,
    output_dir:   str,
    lag_names:    Optional[list] = None,
    metrics:      Optional[dict] = None,
    attribution:  "pd.DataFrame | None" = None,
    monthly_rets: Optional[pd.Series] = None,
    initial_cash: float = 1_000_000.0,
) -> str:
    """Multi-panel portfolio summary chart.

    Always rendered
    ---------------
    Panel 1 — Portfolio equity normalised to 100 (green/red fill vs baseline).
               Key metrics annotated in the top-right corner.
    Panel 2 — Drawdown (%).
    Panel 3 — Monthly returns bar chart (green = positive, red = negative).

    Optional panel (when *attribution* is supplied)
    -----------------------------------------------
    Panel 4 — Per-lag net P&L horizontal bar chart, sorted by contribution.

    Parameters
    ----------
    equity       : Daily portfolio-NAV pd.Series with DatetimeIndex.
    output_dir   : Directory to write ``portfolio_chart.png``.
    lag_names    : List of lag names for the title subtitle.
    metrics      : dict from ``compute_metrics(equity)`` — annotated on chart.
    attribution  : pd.DataFrame with columns ``lag_name`` and ``net_pnl``
                   (output of ``lag_attribution()``).  Drives Panel 4.
    monthly_rets : pd.Series of monthly % returns (output of ``monthly_returns()``).
                   If omitted, computed internally.
    initial_cash : Used only to label the y-axis baseline.

    Returns
    -------
    Absolute path to the saved PNG file.
    """
    eq = equity.dropna()
    if len(eq) < 2:
        return ""

    norm_eq  = eq / eq.iloc[0] * 100.0
    roll_max = norm_eq.expanding().max()
    dd_pct   = (norm_eq - roll_max) / roll_max * 100.0
    max_dd   = float(dd_pct.min())

    # ── monthly returns ───────────────────────────────────────────────────
    if monthly_rets is None or monthly_rets.empty:
        try:
            monthly_rets = eq.resample("ME").last().pct_change().dropna() * 100.0
        except ValueError:
            monthly_rets = eq.resample("M").last().pct_change().dropna() * 100.0

    has_attribution = (
        attribution is not None
        and not attribution.empty
        and "lag_name" in attribution.columns
        and "net_pnl" in attribution.columns
    )

    n_panels = 4 if has_attribution else 3
    height_ratios = [2.5, 1, 1.2, 1.2] if has_attribution else [2.5, 1, 1.2]

    n_lags = len(lag_names) if lag_names else "?"
    title  = f"Portfolio  ({n_lags} strategies)  —  WFA"

    fig, axes = plt.subplots(
        n_panels, 1,
        figsize=(14, 4 * n_panels),
        sharex=False,  # monthly bars have a different index; don't share x
        gridspec_kw={"height_ratios": height_ratios},
    )
    if n_panels == 3:
        ax1, ax2, ax3 = axes
        ax4 = None
    else:
        ax1, ax2, ax3, ax4 = axes

    fig.subplots_adjust(hspace=0.35)
    fig.suptitle(title, fontsize=13, fontweight="bold", y=0.99)

    date_fmt = mdates.DateFormatter("%Y-%m")

    # ── Panel 1: equity ───────────────────────────────────────────────────
    ax1.plot(norm_eq.index, norm_eq.values, color="#1B5E20", linewidth=1.5)
    ax1.axhline(100.0, color="#9E9E9E", linewidth=0.6, linestyle="--")
    ax1.fill_between(norm_eq.index, 100.0, norm_eq.values,
                     where=norm_eq.values >= 100.0, interpolate=True,
                     alpha=0.15, color="#4CAF50")
    ax1.fill_between(norm_eq.index, 100.0, norm_eq.values,
                     where=norm_eq.values < 100.0, interpolate=True,
                     alpha=0.15, color="#F44336")
    ax1.set_ylabel("Equity (norm. 100)", fontsize=9)
    ax1.set_title("Portfolio Equity", fontsize=9, loc="left")
    ax1.xaxis.set_major_formatter(date_fmt)
    ax1.tick_params(axis="x", labelrotation=30, labelsize=7)

    # Annotate key metrics in the corner.
    if metrics:
        m_text = (
            f"Sharpe {metrics.get('sharpe', float('nan')):.2f}  |  "
            f"CAGR {metrics.get('cagr', float('nan')) * 100:.1f}%  |  "
            f"MaxDD {metrics.get('max_drawdown', float('nan')) * 100:.1f}%  |  "
            f"Calmar {metrics.get('calmar', float('nan')):.2f}"
        )
        ax1.text(
            0.99, 0.97, m_text,
            transform=ax1.transAxes, fontsize=8,
            ha="right", va="top",
            bbox=dict(boxstyle="round,pad=0.3", facecolor="white", alpha=0.7),
        )

    # ── Panel 2: drawdown ─────────────────────────────────────────────────
    ax2.fill_between(dd_pct.index, dd_pct.values, 0.0, alpha=0.55, color="#F44336")
    ax2.plot(dd_pct.index, dd_pct.values, color="#B71C1C", linewidth=0.8)
    ax2.axhline(0.0, color="#9E9E9E", linewidth=0.6, linestyle="--")
    ax2.set_ylabel("Drawdown (%)", fontsize=9)
    ax2.set_title(f"Drawdown  (Max = {max_dd:.1f}%)", fontsize=9, loc="left")
    ax2.xaxis.set_major_formatter(date_fmt)
    ax2.tick_params(axis="x", labelrotation=30, labelsize=7)

    # ── Panel 3: monthly returns bar ──────────────────────────────────────
    if not monthly_rets.empty:
        bar_colors = [
            "#4CAF50" if v >= 0.0 else "#F44336"
            for v in monthly_rets.values
        ]
        # Convert PeriodIndex / DatetimeIndex to matplotlib dates
        try:
            bar_x = monthly_rets.index.to_timestamp()
        except AttributeError:
            bar_x = monthly_rets.index

        ax3.bar(bar_x, monthly_rets.values, color=bar_colors, width=20, align="center")
        ax3.axhline(0.0, color="#9E9E9E", linewidth=0.7, linestyle="--")
        ax3.set_ylabel("Return (%)", fontsize=9)
        ax3.set_title("Monthly Returns", fontsize=9, loc="left")
        ax3.xaxis.set_major_formatter(date_fmt)
        ax3.tick_params(axis="x", labelrotation=30, labelsize=7)

        # Mark best and worst month.
        if len(monthly_rets) > 0:
            best_v  = float(monthly_rets.max())
            worst_v = float(monthly_rets.min())
            ax3.text(
                0.99, 0.97,
                f"Best {best_v:+.1f}%   Worst {worst_v:+.1f}%",
                transform=ax3.transAxes, fontsize=8,
                ha="right", va="top",
                bbox=dict(boxstyle="round,pad=0.3", facecolor="white", alpha=0.7),
            )
    else:
        ax3.set_visible(False)

    # ── Panel 4: per-lag attribution (optional) ───────────────────────────
    if has_attribution and ax4 is not None:
        attr = attribution.sort_values("net_pnl")
        bar_colors = [
            "#4CAF50" if v >= 0.0 else "#F44336"
            for v in attr["net_pnl"].values
        ]
        ax4.barh(attr["lag_name"], attr["net_pnl"], color=bar_colors, height=0.6)
        ax4.axvline(0.0, color="#9E9E9E", linewidth=0.7, linestyle="--")
        ax4.set_xlabel("Net P&L (USD)", fontsize=9)
        ax4.set_title("Per-Lag P&L Attribution", fontsize=9, loc="left")
        ax4.tick_params(axis="y", labelsize=7)

    # ── save ─────────────────────────────────────────────────────────────
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "portfolio_chart.png")
    fig.savefig(out_path, dpi=120, bbox_inches="tight")
    plt.close(fig)
    return out_path
