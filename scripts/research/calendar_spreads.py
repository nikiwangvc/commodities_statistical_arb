"""Calendar-spread research for the p010 final presentation (Nour, 2026-12-04).

Within one underlying, trade near minus far dated contracts 1:1.

Mean-reversion rule (pre-set, not tuned):
  * spread S = near close - far close, for a fixed contract pair, both legs
    must print a bar that day;
  * z = (S - mean) / std over the last WINDOW joint observations of that pair;
  * signal at close t, fill at close t+1 (same protocol as the paper engine);
  * enter when |z| >= ENTRY (short the spread when z > 0), exit when
    |z| <= EXIT, |z| >= STOP, after MAX_HOLD days, or when the pair stops
    being the active pair (roll);
  * costs: SLIP_TICKS ticks per leg per side plus FEE per contract per side.

The active pair on day t is the two nearest contracts that are still more
than ROLL_DAYS calendar days from both expiration and the first day of
their delivery month (a conservative first-notice proxy).
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(r"C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/"
            r"eligible_dated_contract_bars_through_latest.csv.gz")
# Dollar (or CAD for RS) value of a 1.0 move in the Databento quoted price.
POINT_VALUE = {"CB": 200, "CC": 10, "CL": 1000, "CSC": 20000, "CT": 500, "DC": 2000,
               "HO": 42000, "RS": 20, "ZO": 50, "ZR": 2000, "ZC": 50}
CURRENCY = {"RS": "CAD"}
OOS_START = pd.Timestamp("2026-05-01")
FEE = 2.96


@dataclass(frozen=True)
class Rule:
    window: int = 60
    entry: float = 2.0
    exit: float = 0.5
    stop: float = 4.0
    max_hold: int = 10
    roll_days: int = 20
    slip_ticks: float = 1.0
    far_rank: int = 1  # 1 = next contract, 2 = the one after


def load_source(bloomberg=None):
    """Databento dated bars by default, or the values-only Bloomberg workbook."""
    if bloomberg:
        from bloomberg_loader import load_bloomberg
        return load_bloomberg(bloomberg)
    return load()


def load(path=DATA):
    cols = ["ts_event", "raw_symbol", "close", "volume", "product_root", "min_price_increment",
            "expiration", "delivery_month"]
    frame = pd.read_csv(path, usecols=cols)
    frame["date"] = pd.to_datetime(frame.ts_event.str[:10])
    frame["expiration"] = pd.to_datetime(frame.expiration.str[:10])
    frame["delivery"] = pd.to_datetime(frame.delivery_month + "-01")
    # Sunday-dated bars are partial Globex evening sessions; the paper engine
    # drops them too (drop_weekend_rows).
    frame = frame[(frame.volume > 0) & frame.close.notna() & (frame.date.dt.weekday < 5)]
    return frame.drop(columns="ts_event").rename(columns={"product_root": "root",
                                                          "raw_symbol": "symbol",
                                                          "min_price_increment": "tick"})


def active_pairs(bars, rule):
    """Map each date to (near, far) using contracts listed on that date."""
    meta = bars.groupby("symbol").agg(expiration=("expiration", "first"),
                                      delivery=("delivery", "first")).sort_values("expiration")
    cutoff = np.minimum(meta.expiration, meta.delivery) - pd.Timedelta(days=rule.roll_days)
    pairs = {}
    listed = bars.groupby("date").symbol.apply(set)
    for day, symbols in listed.items():
        live = [s for s in meta.index if s in symbols and day < cutoff[s]]
        if len(live) > rule.far_rank:
            pairs[day] = (live[0], live[rule.far_rank])
    return pairs


def run_root(bars, root, rule):
    bars = bars[bars.root == root]
    close = bars.pivot_table(index="date", columns="symbol", values="close")
    volume = bars.pivot_table(index="date", columns="symbol", values="volume")
    tick = bars.tick.iloc[0]
    pv = POINT_VALUE[root]
    pairs = active_pairs(bars, rule)
    dates = sorted(pairs)
    cost_side = 2 * (rule.slip_ticks * tick * pv + FEE)  # both legs, one side

    def zscore(pair, day):
        spread = (close[pair[0]] - close[pair[1]]).loc[:day].dropna()
        if len(spread) < rule.window or spread.index[-1] != day:
            return None, None
        hist = spread.iloc[-rule.window:]
        sd = hist.std(ddof=1)
        if not sd or not np.isfinite(sd):
            return None, None
        return (spread.iloc[-1] - hist.mean()) / sd, spread.iloc[-1]

    trades, daily, pos = [], [], None
    pending = None  # (action, side, pair, z) decided at close, filled next joint close
    for day in dates:
        pair = pairs[day]
        # Fill yesterday's decision at today's close if both legs print.
        if pending:
            action, side, ppair, zsig = pending
            s_now = close.at[day, ppair[0]] - close.at[day, ppair[1]] \
                if ppair[0] in close and ppair[1] in close else np.nan
            if np.isfinite(s_now):
                if action == "enter":
                    pos = dict(pair=ppair, side=side, entry_day=day, entry_s=s_now, z_entry=zsig,
                               last_s=s_now, held=0)
                elif pos:
                    pnl = pos["side"] * (s_now - pos["entry_s"]) * pv
                    trades.append(dict(root=root, near=pos["pair"][0], far=pos["pair"][1],
                                       side="long" if pos["side"] > 0 else "short",
                                       entry=pos["entry_day"].date(), exit=day.date(),
                                       hold_days=pos["held"], z_entry=round(pos["z_entry"], 2),
                                       reason=action, gross=pnl, cost=2 * cost_side,
                                       net=pnl - 2 * cost_side,
                                       min_leg_volume=int(volume.loc[pos["entry_day"], list(pos["pair"])].fillna(0).min())))
                    pos = None
                pending = None
        if pos:
            s_now = close.at[day, pos["pair"][0]] - close.at[day, pos["pair"][1]]
            if np.isfinite(s_now):
                pos["last_s"] = s_now
            pos["held"] += 1
            if pos["pair"] != pair:
                pending = ("roll", 0, pos["pair"], np.nan)
                continue
            z, _ = zscore(pos["pair"], day)
            if z is None:
                continue
            if abs(z) <= rule.exit:
                pending = ("exit", 0, pos["pair"], z)
            elif abs(z) >= rule.stop:
                pending = ("stop", 0, pos["pair"], z)
            elif pos["held"] >= rule.max_hold:
                pending = ("time", 0, pos["pair"], z)
            continue
        z, _ = zscore(pair, day)
        if z is not None and rule.entry <= abs(z) < rule.stop:
            pending = ("enter", -int(np.sign(z)), pair, z)
    return pd.DataFrame(trades)


def summarize(trades, label):
    if trades.empty:
        return dict(label=label, trades=0)
    net = trades.net
    return dict(label=label, trades=len(trades), win_rate=round((net > 0).mean(), 2),
                net=round(net.sum(), 0), gross=round(trades.gross.sum(), 0),
                avg_net=round(net.mean(), 0), avg_hold=round(trades.hold_days.mean(), 1),
                worst=round(net.min(), 0),
                t_stat=round(net.mean() / net.std(ddof=1) * np.sqrt(len(net)), 2) if len(net) > 2 else None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("data/research/calendar"))
    parser.add_argument("--roots", nargs="*")
    parser.add_argument("--bloomberg", type=Path, help="values-only Bloomberg workbook")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    bars = load_source(args.bloomberg)
    args.roots = args.roots or sorted(set(bars.root) & set(POINT_VALUE))
    variants = {"base": Rule(), "far2": Rule(far_rank=2), "slip3": Rule(slip_ticks=3),
                "entry1.5": Rule(entry=1.5), "hold5": Rule(max_hold=5), "hold20": Rule(max_hold=20)}
    rows, all_trades = [], []
    for name, rule in variants.items():
        for root in args.roots:
            trades = run_root(bars, root, rule)
            if not trades.empty:
                trades["variant"] = name
                all_trades.append(trades)
                oos = pd.to_datetime(trades.entry) >= OOS_START
                rows.append(dict(variant=name, root=root, ccy=CURRENCY.get(root, "USD"),
                                 **{f"is_{k}": v for k, v in summarize(trades[~oos], "is").items() if k != "label"},
                                 **{f"oos_{k}": v for k, v in summarize(trades[oos], "oos").items() if k != "label"}))
            else:
                rows.append(dict(variant=name, root=root, ccy=CURRENCY.get(root, "USD"), is_trades=0, oos_trades=0))
    summary = pd.DataFrame(rows)
    trades = pd.concat(all_trades, ignore_index=True)
    summary.to_csv(args.out / "summary.csv", index=False)
    trades.to_csv(args.out / "trades.csv", index=False)
    (args.out / "rules.json").write_text(json.dumps({k: asdict(v) for k, v in variants.items()}, indent=2))
    pd.set_option("display.width", 250)
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
