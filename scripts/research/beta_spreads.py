"""Cross-underlying beta spreads with rolling windows (Nour, 2026-12-04).

For each pair (A, B):
  * build a roll-safe log price index per root from same-contract daily
    returns of the active near contract;
  * on each day fit log A = a + beta * log B over the last W days;
  * z = residual z-score over the last 60 days with today's fit;
  * enter |z| >= 2, exit |z| <= 0.5, stop |z| >= 4, time stop
    clip(round(3 * half-life), 3, 20) days, half-life from an AR(1) on the
    residual over the same W days; signal at close t, fill at close t+1;
  * P&L per $100k of A notional, short beta * $100k of B (A long when z < 0);
  * cost per leg per side: SLIP_TICKS ticks plus the $2.96 fee, as a
    fraction of contract value.

No Johansen gate. Windows: 252, 504 and 756 days. The 756-day (3-year) window
needs history before 2023: Databento runs return no trades, Bloomberg runs do.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

import calendar_spreads as cs

PAIRS = [("CB", "CSC"), ("CSC", "DC"), ("CB", "DC"), ("CL", "HO"), ("CSC", "ZO"), ("ZC", "ZO")]
NOTIONAL = 100_000


def index_series(bars, root, rule=cs.Rule()):
    sub = bars[bars.root == root]
    close = sub.pivot_table(index="date", columns="symbol", values="close")
    pairs = cs.active_pairs(sub, rule)
    rets, level, cost = {}, {}, {}
    tick = sub.tick.iloc[0]
    pv = cs.POINT_VALUE[root]
    for day in sorted(pairs):
        near = pairs[day][0]
        col = close[near].loc[:day].dropna()
        if len(col) >= 2 and col.index[-1] == day:
            rets[day] = np.log(col.iloc[-1] / col.iloc[-2])
            level[day] = col.iloc[-1]
            cost[day] = (rule.slip_ticks * tick * pv + cs.FEE) / (col.iloc[-1] * pv)
    frame = pd.DataFrame(dict(ret=rets, price=level, cost=cost))
    frame["log_index"] = frame.ret.cumsum()
    return frame


def run_pair(idx_a, idx_b, window):
    joint = idx_a.add_suffix("_a").join(idx_b.add_suffix("_b"), how="inner").dropna()
    # Re-base both indexes on joint days so returns line up.
    la, lb = joint.ret_a.cumsum(), joint.ret_b.cumsum()
    trades, pos, pending = [], None, None
    days = joint.index
    for i in range(window, len(days)):
        day = days[i]
        if pending:
            action, side, beta, zsig, hold = pending
            if action == "enter":
                pos = dict(side=side, beta=beta, entry=day, la=la.iloc[i], lb=lb.iloc[i], z=zsig,
                           held=0, max_hold=hold, cost=joint.cost_a.iloc[i] + abs(beta) * joint.cost_b.iloc[i])
            else:
                gross = pos["side"] * ((la.iloc[i] - pos["la"]) - pos["beta"] * (lb.iloc[i] - pos["lb"]))
                cost = 2 * pos["cost"]
                trades.append(dict(entry=pos["entry"].date(), exit=day.date(), side=pos["side"],
                                   beta=round(pos["beta"], 3), z_entry=round(pos["z"], 2),
                                   hold_days=pos["held"], reason=action,
                                   gross=gross * NOTIONAL, net=(gross - cost) * NOTIONAL))
                pos = None
            pending = None
        ya, xb = la.iloc[i - window + 1:i + 1], lb.iloc[i - window + 1:i + 1]
        beta, alpha = np.polyfit(xb, ya, 1)
        resid = ya - alpha - beta * xb
        z_hist = resid.iloc[-60:]
        z = (resid.iloc[-1] - z_hist.mean()) / z_hist.std(ddof=1)
        lagged = resid.shift(1).dropna()
        phi = np.polyfit(lagged, resid.iloc[1:], 1)[0]
        half_life = -np.log(2) / np.log(phi) if 0 < phi < 1 else np.inf
        hold = int(np.clip(round(3 * half_life), 3, 20)) if np.isfinite(half_life) else 20
        if pos:
            pos["held"] += 1
            if abs(z) <= 0.5:
                pending = ("exit", 0, 0, z, 0)
            elif abs(z) >= 4:
                pending = ("stop", 0, 0, z, 0)
            elif pos["held"] >= pos["max_hold"]:
                pending = ("time", 0, 0, z, 0)
        elif 2 <= abs(z) < 4 and beta > 0:
            pending = ("enter", -int(np.sign(z)), beta, z, hold)
    return pd.DataFrame(trades)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/research/beta_spreads"))
    parser.add_argument("--bloomberg", type=Path, help="values-only Bloomberg workbook")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    bars = cs.load_source(args.bloomberg)
    present = set(bars.root)
    pairs = [pair for pair in PAIRS if set(pair) <= present]
    indexes = {root: index_series(bars, root) for root in {r for pair in pairs for r in pair}}
    rows, all_trades = [], []
    for a, b in pairs:
        for window in (252, 504, 756):
            trades = run_pair(indexes[a], indexes[b], window)
            label = dict(pair=f"{a}/{b}", window=window)
            if trades.empty:
                rows.append(dict(label, trades=0))
                continue
            all_trades.append(trades.assign(**label))
            oos = pd.to_datetime(trades.entry) >= cs.OOS_START
            net = trades.net
            rows.append(dict(label, first_signal=trades.entry.min(), trades=len(trades), oos_trades=int(oos.sum()),
                             win_rate=round((net > 0).mean(), 2), net=round(net.sum()),
                             avg_net=round(net.mean()), avg_hold=round(trades.hold_days.mean(), 1),
                             worst=round(net.min()), oos_net=round(net[oos].sum()),
                             t_stat=round(net.mean() / net.std(ddof=1) * np.sqrt(len(net)), 2) if len(net) > 2 else None))
    summary = pd.DataFrame(rows)
    summary.to_csv(args.out / "summary.csv", index=False)
    if all_trades:
        pd.concat(all_trades, ignore_index=True).to_csv(args.out / "trades.csv", index=False)
    pd.set_option("display.width", 250)
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
