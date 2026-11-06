"""Task 3 for CL/HO and HO/HO2: test refinements, decided in advance, on two samples.

  A) Report window 2023-11-20 -> 2026-04-10, the same inputs as the native replication
     (data/future/prices_cl_ho_ho2, built from the team Databento files).
  B) Longer history 2019-01 -> 2026-10 from Mia's own Databento download
     (independent check that a refinement is not tuned to 7 trades).

All runs: timing-correct (signal at close D, fill at next paired close), $2/contract.
The configurations were fixed before running; there is no parameter search.

    python3 -B refinements/cl_ho_refinements.py        (from the repository root)

engine.py in this folder is an independent pandas re-implementation of the repository
strategy (same estimation, signal, stop and sizing rules; simple daily mark-to-market
instead of NautilusTrader). With the report settings it matches the native run: CL/HO
+9.5% vs +9.3%, HO/HO2 -0.8% vs -1.0%, identical trade counts, winners and holding periods.
"""
import sys, os, json
from dataclasses import replace
import pandas as pd, numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
args = sys.argv[1:]
engine_dir = args[0] if len(args) > 0 else HERE
short_dir = args[1] if len(args) > 1 else os.path.join(ROOT, "data/future/prices_cl_ho_ho2")
long_dir = args[2] if len(args) > 2 else os.path.join(ROOT, "data/future/prices_cl_ho_long")
out = args[3] if len(args) > 3 else HERE
sys.path.insert(0, engine_dir)
from engine import StratCfg, ExecCfg, Portfolio, compute_metrics

PV = {"CL": 1000.0, "HO": 42000.0, "HO2": 42000.0}
PAIRS = {"CL/HO": ("CL", "HO"), "HO/HO2": ("HO", "HO2")}


def short_data():
    s = {k: pd.read_csv(os.path.join(short_dir, f"{k}.csv"), index_col=0, parse_dates=True).close for k in PV}
    return s


def long_data():
    d = {k: pd.read_csv(os.path.join(long_dir, f"{k}.csv"), index_col=0, parse_dates=True) for k in ("CL", "HO")}
    return {"CL": d["CL"].front_adj, "HO": d["HO"].front_adj, "HO2": d["HO"].back_adj}, d


def frame(series, a, b, start, end):
    df = pd.concat([series[a], series[b]], axis=1, join="inner").dropna()
    df = df[df.index.dayofweek < 5]
    hist = df[df.index < start].iloc[-199:]
    ev = df[(df.index >= start) & (df.index <= end)]
    return pd.concat([hist, ev])


def run(df, a, b, scfg, ecfg, rolls=None):
    def leg(col, roll):
        return pd.DataFrame({"front_adj": col, "front_raw": col, "back_adj": col, "back_raw": col,
                             "roll": roll if roll is not None else False})
    ra = rolls[0].reindex(df.index).fillna(False) if rolls else None
    rb = rolls[1].reindex(df.index).fillna(False) if rolls else None
    data = {"A": leg(df.iloc[:, 0], ra), "B": leg(df.iloc[:, 1], rb)}
    meta = {"A": {"point_value_usd": PV[a]}, "B": {"point_value_usd": PV[b]}}
    return Portfolio([{"name": f"{a}/{b}", "a": ("A", "front"), "b": ("B", "front")}], data, meta, scfg, ecfg, 1e7).run()


BASE = StratCfg(risk_pct=0.05, johansen_filter=True)
TIMED = ExecCfg(fill_next_day=True)
VT = dict(sizing="vol_target", vol_target_ann=0.075)
CONFIGS = [
    ("R0 Replication (report settings, timing-correct)", BASE, TIMED),
    ("R1 Economic hedge (beta = 1), no Johansen gate", replace(BASE, hedge_mode="unit"), TIMED),
    ("R1b Economic hedge (beta = 1), Johansen gate kept", replace(BASE, hedge_mode="unit_gated"), TIMED),
    ("R2 Volatility-target sizing 7.5% + 3x leverage cap", replace(BASE, **VT), replace(TIMED, max_gross_leverage=3.0)),
    ("R3 = R1 + R2", replace(BASE, hedge_mode="unit", **VT), replace(TIMED, max_gross_leverage=3.0)),
    ("R4 = R3 + realistic costs (5 bp slippage, roll costs)", replace(BASE, hedge_mode="unit", **VT),
     replace(TIMED, max_gross_leverage=3.0, slippage_pct=0.0005, roll_cost=True)),
]


def main():
    os.makedirs(out, exist_ok=True)
    rows = []
    s_short = short_data()
    s_long, raw_long = long_data()
    samples = {"A report window 2023-11 to 2026-04 (team data)": (s_short, "2023-11-20", "2026-04-10", None),
               "B long history 2019-10 to 2026-10 (own data)": (s_long, "2019-10-01", "2026-10-30", raw_long)}
    for sample, (series, start, end, raw) in samples.items():
        for pair, (a, b) in PAIRS.items():
            df = frame(series, a, b, start, end)
            rolls = None
            if raw is not None:
                rolls = (raw["CL"].roll if a == "CL" else raw["HO"].roll, raw["HO"].roll)
            for label, scfg, ecfg in CONFIGS:
                if not ecfg.roll_cost:
                    r = run(df, a, b, scfg, ecfg)
                else:
                    r = run(df, a, b, scfg, ecfg, rolls) if rolls else run(df, a, b, scfg, replace(ecfg, roll_cost=False, slippage_pct=0.0005))
                eq = r["equity"][df.index[199] - pd.Timedelta(days=3):]
                m = compute_metrics(eq); t = r["trades"]
                rows.append(dict(sample=sample, pair=pair, config=label, total_return=m["total_return"], cagr=m["cagr"],
                                 sharpe=m["sharpe"], max_drawdown=m["max_drawdown"], ann_vol=m["ann_vol"],
                                 trades=len(t), win_rate=float((t.pnl > 0).mean()) if len(t) else np.nan,
                                 max_gross_leverage=float(r["gross_leverage"].max()), costs_usd=r["costs"]))
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(out, "refinement_results.csv"), index=False)
    pd.set_option("display.width", 250)
    print(df.drop(columns=["ann_vol", "costs_usd"]).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
