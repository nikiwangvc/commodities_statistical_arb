"""T7 aggregation: synchronized vs native_unsync tables for time_sync_test.md.

Usage: python doc/replication/time_sync_aggregate.py <out_root>
Reads <out_root>/{v1_after,v1_native_unsync,ctzo_sync,ctzo_native_unsync}/<PAIR>/.
"""
import json
import os
import sys

import pandas as pd

root = sys.argv[1]
RUNS = {"CBCSC": ("v1_after", "v1_native_unsync"), "CSCZO": ("v1_after", "v1_native_unsync"),
        "CTZO": ("ctzo_sync", "ctzo_native_unsync")}
DAY = pd.Timedelta(days=1)  # publication_lag_days = 1


def trades(run, pair, unsync):
    d = os.path.join(root, run, pair)
    t = pd.read_csv(os.path.join(d, "trades.csv"))
    if t.empty:
        return []
    fills = pd.read_csv(os.path.join(d, "fills.csv"))
    sig = pd.read_csv(os.path.join(d, "signals.csv"))
    eq = pd.read_csv(os.path.join(d, "daily_equity.csv"))
    dec = pd.read_csv(os.path.join(d, "decisions.csv")) if unsync else None
    out = []
    for r in t.itertuples():
        o, c = pd.Timestamp(r.ts_opened), pd.Timestamp(r.ts_closed)
        so, sc = (o - DAY).date(), (c - DAY).date()
        obs = int(((pd.to_datetime(eq["date"]).dt.date > so) & (pd.to_datetime(eq["date"]).dt.date <= sc)).sum())
        row = {"entry_fill_src": str(so), "exit_fill_src": str(sc), "hold_cal_days": (c - o).days,
               "hold_obs": obs, "pnl": r.net_pnl}
        if unsync:
            # native: signal and fill share the leg-A timestamp
            e = dec[dec["ts_a"] == o.value].iloc[0]
            x = dec[dec["ts_a"] == c.value].iloc[0]
            row.update({"entry_signal_src": str(so), "entry_mismatch": bool(e["mismatch"]),
                        "entry_b_src_used": e["source_date_b"], "entry_b_age_days": e["stale_b_age_days"],
                        "exit_mismatch": bool(x["mismatch"]), "exit_reason": x["actions"]})
            f = fills[(fills["ts_event"] == o.value) | (fills["ts_event"] == c.value)].copy()
            s = json.load(open(os.path.join(d, "summary.json")))
            mults = dict(zip([f"{a}.SIM" for a in s["assets"]], s["multipliers"]))
            sgn = f["side"].map({"BUY": 1.0, "SELL": -1.0})
            # P&L gained by filling at the fill price instead of the leg's own close
            # for the fill's source date (non-zero only where the book was stale).
            f["stale_gain"] = sgn * (f["own_close_on_source_date"] - f["last_px"]) * f["last_qty"] * f["instrument_id"].map(mults)
            row["stale_fill_gain_usd"] = round(float(f["stale_gain"].sum()), 2)
            row["pnl_at_own_closes_usd"] = round(r.net_pnl - row["stale_fill_gain_usd"], 2)
        else:
            entries = sig[sig["action"].isin(["long_spread", "short_spread"])]
            prev = entries[pd.to_datetime(entries["date"]).dt.date < so]["date"]
            exits = sig[~sig["action"].isin(["long_spread", "short_spread"])]
            nx = exits[pd.to_datetime(exits["date"]).dt.date < sc]
            row.update({"entry_signal_src": prev.iloc[-1] if len(prev) else None, "entry_mismatch": False,
                        "exit_reason": nx["action"].iloc[-1] if len(nx) else None})
        out.append(row)
    return out


res = {}
for pair, (srun, urun) in RUNS.items():
    ss = json.load(open(os.path.join(root, srun, pair, "summary.json")))
    us = json.load(open(os.path.join(root, urun, pair, "summary.json")))
    st, ut = trades(srun, pair, False), trades(urun, pair, True)
    for u in ut:
        u["overlaps_sync_trade"] = any(not (u["exit_fill_src"] < s["entry_fill_src"] or u["entry_fill_src"] > s["exit_fill_src"]) for s in st)
    keys = ["total_return", "sharpe", "max_drawdown", "completed_spread_trades", "win_rate",
            "open_native_positions_at_end", "evaluation_observations", "model_fits", "johansen_passing_fits",
            "commissions_usd"]
    res[pair] = {"sync": {k: ss.get(k) for k in keys}, "unsync": {k: us.get(k) for k in keys},
                 "unsync_mismatch_eval": us["timestamp_mismatch_evaluation_decisions"],
                 "unsync_mismatch_all": us["timestamp_mismatch_all_decisions"],
                 "sync_trades": st, "unsync_trades": ut}
print(json.dumps(res, indent=1, default=str))
