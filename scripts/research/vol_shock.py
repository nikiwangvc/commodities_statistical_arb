"""Volatility-shock event study on calendar spreads (Nour, 2026-12-04).

A shock day is a day when the active near contract's log return exceeds
SHOCK_SIGMA times its trailing 60-day standard deviation. On each shock
day we record the same-day move of the near-minus-far spread and the
spread's further move over the next H joint trading days, signed so that
positive means the spread kept moving in the shock direction
(continuation) and negative means it came back (reversion).

Two rules are pre-specified and both reported, since the sign is not
known in advance: FOLLOW the spread move at the shock close, or FADE it,
filled at the next joint close and held H days, with the same cost model
as calendar_spreads.py.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

import calendar_spreads as cs

SHOCK_SIGMA = 3.0
HORIZONS = (1, 3, 5, 10)


def events(bars, root, rule=cs.Rule()):
    sub = bars[bars.root == root]
    close = sub.pivot_table(index="date", columns="symbol", values="close")
    pairs = cs.active_pairs(sub, rule)
    dates = sorted(pairs)
    pv, tick = cs.POINT_VALUE[root], sub.tick.iloc[0]
    cost = 4 * (rule.slip_ticks * tick * pv + cs.FEE)  # round trip, two legs
    rows = []
    for i, day in enumerate(dates):
        near, far = pairs[day]
        series = close[near].loc[:day].dropna()
        if len(series) < 62 or series.index[-1] != day:
            continue
        ret = np.log(series).diff()
        sigma = ret.iloc[-61:-1].std(ddof=1)
        if not sigma or abs(ret.iloc[-1]) < SHOCK_SIGMA * sigma:
            continue
        spread = (close[near] - close[far]).dropna()
        if day not in spread.index:
            continue
        loc = spread.index.get_loc(day)
        if loc < 61:
            continue
        s_prev, s_day = spread.iloc[loc - 1], spread.iloc[loc]
        sd = spread.iloc[loc - 60:loc].diff().std(ddof=1)
        direction = np.sign(s_day - s_prev) or 1.0
        row = dict(root=root, date=day.date(), near=near, far=far,
                   near_return=round(ret.iloc[-1], 4), sigma_multiple=round(abs(ret.iloc[-1]) / sigma, 1),
                   spread_move=s_day - s_prev, spread_move_sd=round((s_day - s_prev) / sd, 1) if sd else np.nan)
        for h in HORIZONS:
            if loc + 1 + h < len(spread):
                entry = spread.iloc[loc + 1]  # filled at the next joint close
                later = spread.iloc[loc + 1 + h]
                row[f"cont_{h}d"] = direction * (later - s_day)  # move after the shock close
                row[f"follow_{h}d"] = direction * (later - entry) * pv - cost
                row[f"fade_{h}d"] = -direction * (later - entry) * pv - cost
        rows.append(row)
    return pd.DataFrame(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/research/vol_shock"))
    parser.add_argument("--bloomberg", type=Path, help="values-only Bloomberg workbook")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    bars = cs.load_source(args.bloomberg)
    roots = sorted(set(bars.root) & set(cs.POINT_VALUE))
    frame = pd.concat([events(bars, root) for root in roots], ignore_index=True)
    frame.to_csv(args.out / "events.csv", index=False)
    rows = []
    for root, group in frame.groupby("root"):
        row = dict(root=root, ccy=cs.CURRENCY.get(root, "USD"), shocks=len(group),
                   median_spread_move_sd=group.spread_move_sd.abs().median())
        for h in HORIZONS:
            col = group[f"cont_{h}d"].dropna()
            row[f"reverted_{h}d"] = round((col < 0).mean(), 2) if len(col) else np.nan
        for h in (3, 5):
            for side in ("follow", "fade"):
                col = group[f"{side}_{h}d"].dropna()
                row[f"{side}_{h}d_net"] = round(col.sum(), 0)
                row[f"{side}_{h}d_win"] = round((col > 0).mean(), 2) if len(col) else np.nan
        rows.append(row)
    summary = pd.DataFrame(rows)
    summary.to_csv(args.out / "summary.csv", index=False)
    pd.set_option("display.width", 250)
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
