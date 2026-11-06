"""Aggregate the T5 fill-timing / parameter sensitivity grid (read-only on run outputs).

Usage:
    python doc/replication/timing_sensitivity_aggregate.py \
        data/future/backtest/pdf14_cb_csc_zo_20261105/sensitivity

Reads each run's summary.json, manifest.json, trades.csv (native positions),
submissions.csv and daily_equity.csv; writes grid_trades.csv and grid_runs.csv
into the sensitivity dir and prints markdown rows.  No numbers are rounded in
the CSVs.

Trade dates are *source* (close) dates: native fills are stamped at D+1 00:00
UTC because of the publication lag, so the source date is ts - 1 day.
hold_cal_days = exit fill source date - entry fill source date (calendar days);
hold_obs = paired evaluation observations from entry fill to exit fill.
"""
import json
import os
import sys

import pandas as pd

root = sys.argv[1]
runs = sorted(d for d in os.listdir(root)
              if os.path.isdir(os.path.join(root, d)) and (d.startswith("d1_") or d.startswith("same_bar_")))
run_rows, trade_rows = [], []
for run in runs:
    man = json.load(open(os.path.join(root, run, "manifest.json"), encoding="utf-8"))
    for pair in ("CBCSC", "CSCZO"):
        pdir = os.path.join(root, run, pair)
        s = json.load(open(os.path.join(pdir, "summary.json"), encoding="utf-8"))
        trades = pd.read_csv(os.path.join(pdir, "trades.csv"))
        subs = pd.read_csv(os.path.join(pdir, "submissions.csv")) if os.path.getsize(
            os.path.join(pdir, "submissions.csv")) > 2 else pd.DataFrame()
        eq_dates = pd.to_datetime(pd.read_csv(os.path.join(pdir, "daily_equity.csv"))["date"])
        # one row per submitted intent batch (first leg of each signal)
        batches = subs.drop_duplicates("signal_ts").reset_index(drop=True) if len(subs) else subs
        entries = batches[batches["reason"] == "entry"].reset_index(drop=True) if len(batches) else batches
        exits = batches[batches["reason"] != "entry"].reset_index(drop=True) if len(batches) else batches
        cells = []
        for i, t in trades.iterrows():
            o = (pd.Timestamp(t["ts_opened"]) - pd.Timedelta(days=1)).tz_localize(None).normalize()
            c = (pd.Timestamp(t["ts_closed"]) - pd.Timedelta(days=1)).tz_localize(None).normalize()
            hold_obs = int(((eq_dates > o) & (eq_dates <= c)).sum())
            row = {
                "run": run, "pair": pair, "trade": i + 1,
                "entry_signal_date": entries.loc[i, "signal_date"] if i < len(entries) else None,
                "entry_z": entries.loc[i, "z"] if i < len(entries) else None,
                "entry_fill_date": str(o.date()), "exit_fill_date": str(c.date()),
                "exit_reason": exits.loc[i, "reason"] if i < len(exits) else None,
                "hold_cal_days": (c - o).days, "hold_obs": hold_obs,
                "net_pnl_usd": float(t["net_pnl"]),
            }
            trade_rows.append(row)
            cells.append(row)
        run_rows.append({
            "run": run, "pair": pair,
            "fill_timing": s.get("fill_timing"),
            "exit_z": man["params"]["exit_z"],
            "halflife_filter_enabled": man["params"]["halflife_filter_enabled"],
            "johansen_filter": man["params"]["johansen_filter"],
            "total_return": s["total_return"], "sharpe": s["sharpe"],
            "max_drawdown": s["max_drawdown"], "trades": s["completed_spread_trades"],
            "win_rate": s["win_rate"], "entry_signals": s["entry_signals"],
            "open_at_end": s["open_native_positions_at_end"],
            "final_unrealized_pnl": s["final_unrealized_pnl"],
            "config_sha256": man["config_sha256"], "git_commit": man["git_commit"],
            "git_dirty": man["git_dirty"],
            "trades_text": "; ".join(
                f"{r['entry_fill_date']} {r['hold_cal_days']}d/{r['hold_obs']}obs {r['exit_reason']} "
                f"{r['net_pnl_usd']}" for r in cells) or "none",
        })

pd.DataFrame(run_rows).to_csv(os.path.join(root, "grid_runs.csv"), index=False)
pd.DataFrame(trade_rows).to_csv(os.path.join(root, "grid_trades.csv"), index=False)
for pair in ("CBCSC", "CSCZO"):
    print(f"\n## {pair}\n")
    print("| setting | total return | Sharpe | max DD | trades | win rate | open at end | trades: entry fill, hold cal/obs, exit, P&L USD | config sha256 (12) |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in run_rows:
        if r["pair"] != pair:
            continue
        print(f"| {r['run']} | {r['total_return']} | {r['sharpe']} | {r['max_drawdown']} | {r['trades']} | "
              f"{r['win_rate']} | {r['open_at_end']} | {r['trades_text']} | {r['config_sha256'][:12]} |")
