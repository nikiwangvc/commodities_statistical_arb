"""Deck figures for the p010 final presentation (light theme PNGs).

Reads the outputs of calendar_spreads.py, vol_shock.py and beta_spreads.py
in data/research/ plus the Databento bars, and writes doc/research/figures/.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import beta_spreads as bs
import calendar_spreads as cs

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "data/research"
OUT = ROOT / "doc/research/figures"
SOURCE = "Databento daily closes, 2023-01 → latest"
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11, "axes.edgecolor": AXIS, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "figure.facecolor": "white",
    "axes.facecolor": "white", "axes.titlesize": 14, "axes.titleweight": "bold", "axes.titlecolor": INK,
    "axes.titlelocation": "left", "axes.titlepad": 26, "axes.axisbelow": True,
})


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(OUT / name)


def cl_shock(bars):
    cl = bars[bars.root == "CL"].pivot_table(index="date", columns="symbol", values="close")
    spread = (cl["CLK6"] - cl["CLM6"]).loc["2026-01-15":"2026-04-10"].dropna()
    near = cl["CLK6"].dropna()
    ret = np.log(near).diff()
    sigma = ret.rolling(60).std().shift(1)
    shocks = spread.index[(ret.abs() >= 3 * sigma).reindex(spread.index, fill_value=False)]
    fig, ax = plt.subplots(figsize=(10, 4.8))
    ax.plot(spread.index, spread.values, color=BLUE, linewidth=2)
    ax.scatter(shocks, spread.loc[shocks], s=64, color=ORANGE, zorder=3, edgecolor="white", linewidth=2)
    for day in shocks:
        ax.annotate(f"{day:%b %d}", (day, spread.loc[day]), textcoords="offset points", xytext=(0, 9),
                    ha="center", fontsize=9, color=INK2)
    trades = pd.read_csv(RESULTS / "calendar/trades.csv")
    held = trades[(trades.variant == "base") & (trades.near == "CLK6") & (trades.far == "CLM6")]
    for _, trade in held.iterrows():
        entry, exit_ = pd.Timestamp(trade.entry), pd.Timestamp(trade.exit)
        ax.axvspan(entry, exit_, color=GRID, alpha=0.9, zorder=0)
        ax.text(entry - pd.Timedelta(days=1), spread.max() * 0.97,
                f"fade rule: short spread\n{entry:%b %d} → {exit_:%b %d}\nnet {trade.net:+,.0f} USD",
                fontsize=9, color=INK, ha="right", va="top")
    ax.set_title("WTI crude: May–June 2026 calendar spread during the early-2026 shock")
    ax.text(0, 1.02, f"CLK6 − CLM6, USD/bbl. {SOURCE}. Orange dots: near-contract move ≥ 3σ of trailing 60-day vol.",
            transform=ax.transAxes, fontsize=9.5, color=INK2)
    ax.set_ylabel("Spread (USD/bbl)")
    save(fig, "fig1_cl_shock_term_structure.png")


def trade_counts():
    cal = pd.read_csv(RESULTS / "calendar/summary.csv")
    cal = cal[cal.variant == "base"].assign(total=lambda f: f.is_trades.fillna(0) + f.oos_trades.fillna(0))
    beta = pd.read_csv(RESULTS / "beta_spreads/summary.csv")
    beta = beta[beta.window == 252]
    rows = [("Original pairs: CB/CSC", 1, "Original (Johansen gate)"),
            ("Original pairs: CSC/ZO", 2, "Original (Johansen gate)")]
    rows += [(f"Beta spread 1y: {p}", int(n), "Beta spread, rolling 1y, no Johansen")
             for p, n in zip(beta.pair, beta.trades) if p in ("CB/CSC", "CSC/ZO")]
    rows += [(f"Calendar: {r}", int(n), "Calendar spread, near − next")
             for r, n in zip(cal.root, cal.total) if r in ("CB", "CSC", "ZO", "CL", "HO")]
    frame = pd.DataFrame(rows, columns=["label", "trades", "group"])
    colors = {"Original (Johansen gate)": INK2, "Beta spread, rolling 1y, no Johansen": ORANGE,
              "Calendar spread, near − next": BLUE}
    fig, ax = plt.subplots(figsize=(10, 4.8))
    y = np.arange(len(frame))[::-1]
    ax.barh(y, frame.trades, color=[colors[g] for g in frame.group], height=0.62)
    for yi, n in zip(y, frame.trades):
        ax.text(n + 0.6, yi, str(n), va="center", fontsize=10, color=INK)
    ax.set_yticks(y, frame.label)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Trades in backtest")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in colors.values()]
    ax.legend(handles, colors.keys(), frameon=False, loc="upper right", fontsize=9.5)
    ax.set_title("More trades: spreads Nour suggested vs the original pairs rule")
    ax.text(0, 1.02, f"Original: 2023-11 → 2026-04. Spreads: {SOURCE}. Counts, not profits.",
            transform=ax.transAxes, fontsize=9.5, color=INK2)
    save(fig, "fig2_trade_counts.png")


def reversion():
    vol = pd.read_csv(RESULTS / "vol_shock/summary.csv").sort_values("reverted_3d")
    fig, ax = plt.subplots(figsize=(10, 4.8))
    y = np.arange(len(vol))
    ax.barh(y, vol.reverted_3d * 100, color=BLUE, height=0.62)
    for yi, (rate, n) in enumerate(zip(vol.reverted_3d, vol.shocks)):
        ax.text(rate * 100 + 1, yi, f"{rate:.0%}  (n={n})", va="center", fontsize=10, color=INK)
    ax.axvline(50, color=INK2, linestyle="--", linewidth=1)
    ax.text(50.8, -0.45, "50%: coin flip", fontsize=9, color=INK2)
    ax.set_yticks(y, vol.root)
    ax.set_xlim(0, 100)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Share of shocks where the near − next spread reverted within 3 days (%)")
    ax.set_title("After a volatility shock, does the term structure snap back?")
    ax.text(0, 1.02, f"Shock: near-contract daily move ≥ 3σ of trailing 60-day vol. {SOURCE}.",
            transform=ax.transAxes, fontsize=9.5, color=INK2)
    save(fig, "fig3_shock_reversion.png")


def rolling_beta(bars):
    a, b = bs.index_series(bars, "CB"), bs.index_series(bars, "CSC")
    joint = a.add_suffix("_a").join(b.add_suffix("_b"), how="inner").dropna()
    la, lb = joint.ret_a.cumsum(), joint.ret_b.cumsum()
    fig, ax = plt.subplots(figsize=(10, 4.8))
    for window, color, label in ((252, BLUE, "1-year window"), (504, ORANGE, "2-year window"),
                                 (756, AQUA, "3-year window")):
        if len(joint) <= window:
            continue
        betas = pd.Series({joint.index[i]: np.polyfit(lb.iloc[i - window + 1:i + 1], la.iloc[i - window + 1:i + 1], 1)[0]
                           for i in range(window, len(joint))})
        ax.plot(betas.index, betas.values, color=color, linewidth=2, label=f"{label} (latest {betas.iloc[-1]:.2f})")
    ax.legend(frameon=False, loc="upper left", fontsize=10)
    ax.set_ylabel("Beta of log CB on log CSC")
    ax.set_title("CB/CSC hedge ratio is not stable: rolling beta by window")
    ax.text(0, 1.02, f"OLS on roll-safe log price indexes of the active near contract. {SOURCE}.",
            transform=ax.transAxes, fontsize=9.5, color=INK2)
    save(fig, "fig4_cb_csc_rolling_beta.png")


def main(argv=None):
    import argparse
    global RESULTS, OUT, SOURCE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bloomberg", type=Path, help="values-only Bloomberg workbook")
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    RESULTS, OUT = args.results, args.out
    if args.bloomberg:
        SOURCE = "Bloomberg settlements, 2019-01 → 2026-12"
    bars = cs.load_source(args.bloomberg)
    cl_shock(bars)
    trade_counts()
    reversion()
    rolling_beta(bars)


if __name__ == "__main__":
    main()
