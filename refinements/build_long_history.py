"""
Build the 2019-2026 CL / HO / HO2 history used for the robustness tests in refinements/.

Input : refinements/data/mia_databento_CL_HO_generic.csv  (Mia's own Databento download,
        contract-level daily bars ranked into front/second/third contracts)
Output: front_adj/back_adj series per root (HO back = HO2), ratio back-adjusted, with roll flags.

    python3 -B refinements/build_long_history.py refinements/data/mia_databento_CL_HO_generic.csv \
            data/future/prices_cl_ho_long refinements/universe_cl_ho.json
"""
import sys, os, json
import numpy as np
import pandas as pd

ROLL_DAYS = 5

# Bloomberg code -> (statsArb-style symbol, USD value of 1.0 price unit per contract, category)
# FX for non-USD contracts held constant (no FX series in the dataset) - documented limitation.
GBPUSD, EURUSD = 1.27, 1.10
UNIVERSE = {
    "C":   ("ZC",  5000 / 100,        "Agri_Softs"),   # CBOT corn, cents/bu
    "CC":  ("CC",  10,                "Agri_Softs"),   # ICE US cocoa, $/t
    "QCA": ("C",   10 * GBPUSD,       "Agri_Softs"),   # ICE London cocoa, GBP/t
    "CT":  ("CT",  50000 / 100,       "Agri_Softs"),   # ICE cotton #2, cents/lb
    "CHE": ("CSC", 20000,             "Agri_Softs"),   # CME cheese, $/lb
    "UDA": ("CB",  20000 / 100,       "Agri_Softs"),   # CME cash-settled butter, cents/lb
    "DRW": ("DY",  44000 / 100,       "Agri_Softs"),   # CME dry whey, cents/lb
    "MDS": ("CPO", 25,                "Agri_Softs"),   # CME crude palm oil USD, $/t
    "EP":  ("EMA", 50 * EURUSD,       "Agri_Softs"),   # Euronext maize, EUR/t
    "HO":  ("HO",  42000 / 100,       "Energy_Metals"),# NYMEX heating oil, cents/gal
    "NG":  ("NG",  10000,             "Energy_Metals"),# NYMEX nat gas, $/MMBtu
    "XB":  ("RB",  42000 / 100,       "Energy_Metals"),# NYMEX RBOB, cents/gal
    "CO":  ("BZ",  1000,              "Energy_Metals"),# ICE Brent, $/bbl
}


def load(path):
    d = pd.read_csv(path, low_memory=False)
    d = d[d.date.astype(str).str.match(r"\d{4}-")].copy()
    d["date"] = pd.to_datetime(d.date)
    # Trade-based daily bars (Databento ohlcv-1d) have no row on days a thin contract did not trade:
    # carry each CONTRACT's last price forward up to 5 days (never across contracts), volume = 0.
    # ICE US daily bars from Databento contain some close = 0 records (data artefact) -> treat as missing
    d.loc[d.price <= 0, "price"] = np.nan
    if d.fut_cur_gen_ticker.notna().all() and d.price.isna().any():
        d = d.sort_values("date")
        # one-day bad prints in last-trade closes (e.g. ICE white sugar 2023-05-03 at 455 vs ~690):
        # >10% move that fully reverses the next day -> treat as missing
        def despike(p):
            lp = np.log(p); prev = lp.ffill().shift(); nxt = lp.bfill().shift(-1)
            bad = ((lp - prev).abs() > 0.10) & ((nxt - prev).abs() < 0.05)
            return p.mask(bad)
        d["price"] = d.groupby(["commodity", "fut_cur_gen_ticker"]).price.transform(despike)
        d["price"] = d.groupby(["commodity", "fut_cur_gen_ticker"]).price.ffill(limit=5)
        d["volume"] = d.volume.fillna(0)
    return d


def wide(d, code, max_tenor=4):
    s = d[(d.commodity == code) & (d.generic_index <= max_tenor)]
    px = s.pivot_table(index="date", columns="generic_index", values="price", aggfunc="last")
    vol = s.pivot_table(index="date", columns="generic_index", values="volume", aggfunc="last")
    tk = s.pivot_table(index="date", columns="generic_index", values="fut_cur_gen_ticker", aggfunc="last")
    if not {1, 2, 3}.issubset(px.columns):
        return None, None, None
    px = px[px.index.dayofweek < 5]
    vol = vol.reindex(index=px.index, columns=px.columns)
    # Bloomberg fills exchange holidays with the previous row: drop exact repeats of price AND volume
    rep = (px[1] == px[1].shift()) & (vol[1] == vol[1].shift()) & (px[2] == px[2].shift())
    px = px[~rep].dropna(subset=[1, 2])
    if 3 in px.columns:                      # 3rd contract only needed after a roll; thin -> carry forward
        px[3] = px[3].ffill(limit=5)
        px = px.dropna(subset=[3])
    vol = vol.reindex(px.index)
    tk = tk.reindex(px.index) if len(tk) else pd.DataFrame(index=px.index)
    return px, vol, tk


def generic_switch_dates(px, tk, code=None):
    """Dates on which generic 1 moves to the next contract."""
    if 1 in tk.columns and tk[1].notna().mean() > 0.9:
        t = tk[1].ffill()
        return list(px.index[(t != t.shift()) & t.shift().notna()])
    # No contract ticker in the energy sheets -> use exchange expiry rules (monthly contracts).
    #   HO / RB : expire last business day of month M-1  -> generic switches 1st trading day of month
    #   Brent   : expires last business day of month M-2 -> same switch pattern
    #   NG      : expires 3rd-last business day of month -> switch on the 2nd-last trading day
    s = pd.Series(px.index, index=px.index)
    months = s.groupby([s.index.year, s.index.month])
    if code == "NG":
        out = [g.iloc[-2] for _, g in months if len(g) >= 3]
    else:
        out = [g.iloc[0] for _, g in months]
    return out[1:]


def check_switches(px, switches):
    """Share of switch dates where the curve really shifted by one tenor (sanity check)."""
    lp = np.log(px)
    ok = 0
    for dt in switches:
        pos = px.index.get_loc(dt)
        if pos == 0:
            continue
        prev = px.index[pos - 1]
        shift_err = abs(lp.at[dt, 1] - lp.at[prev, 2]) + abs(lp.at[dt, 2] - lp.at[prev, 3])
        stay_err = abs(lp.at[dt, 1] - lp.at[prev, 1]) + abs(lp.at[dt, 2] - lp.at[prev, 2])
        ok += shift_err <= stay_err
    return ok / max(1, len(switches))


def build_symbol(px, vol, switches):
    idx = px.index
    # cycle id: number of generic switches that have happened on/before each date
    sw = pd.Series(0, index=idx); sw.loc[sw.index.isin(switches)] = 1
    cyc = sw.cumsum()
    front_raw = px[1].copy(); back_raw = px[2].copy()
    held_id = cyc.astype(float).copy()           # id of contract held in the front series
    roll_dates = []
    for k in range(cyc.max() + 1):
        dates = idx[cyc == k]
        if len(dates) == 0:
            continue
        expiry = dates[-1]                       # last day the expiring contract is generic 1
        if k == cyc.max():
            continue                             # final, still-live cycle: no roll yet
        window = dates[dates >= expiry - pd.Timedelta(days=60)]
        roll = None
        for dt in window:
            v1, v2 = vol.at[dt, 1], vol.at[dt, 2]
            if dt >= expiry - pd.Timedelta(days=ROLL_DAYS) or (v1 > 0 and v2 > 0 and v2 > v1):
                roll = dt; break
        if roll is None:
            roll = expiry
        after = dates[dates >= roll]
        front_raw.loc[after] = px.loc[after, 2]
        back_raw.loc[after] = px.loc[after, 3]
        held_id.loc[after] = k + 1
        roll_dates.append(roll)
    # ratio backward adjustment (each series independently, like stitcher_ratio.py)
    def ratio_adjust(raw, old_tenor_px):
        adj = raw.copy(); factor = 1.0
        f = pd.Series(1.0, index=idx)
        for r in sorted(roll_dates, reverse=True):
            pos = idx.get_loc(r)
            if pos == 0:
                continue
            new_c = raw.iloc[pos]; old_c = old_tenor_px.iloc[pos]   # same-day close of old & new contract
            factor *= new_c / old_c
            f.iloc[:pos] = factor
        return raw * f, f
    # old contract on roll day = generic1 (front) / generic2 (back)
    front_adj, ff = ratio_adjust(front_raw, px[1])
    back_adj, fb = ratio_adjust(back_raw, px[2])
    roll_flag = pd.Series(idx.isin(roll_dates), index=idx)
    return pd.DataFrame({
        "front_adj": front_adj, "back_adj": back_adj,
        "front_raw": front_raw, "back_raw": back_raw,
        "front_factor": ff, "back_factor": fb,
        "held_id": held_id, "roll": roll_flag,
    })


def main(src, out, universe_json=None):
    os.makedirs(out, exist_ok=True)
    d = load(src)
    meta = {}
    universe = UNIVERSE
    if universe_json:                         # e.g. databento_out/universe_databento.json
        u = json.load(open(universe_json))
        universe = {k: (v["symbol"], v["point_value_usd"], v["category"]) for k, v in u.items()}
    for code, (sym, pv, cat) in universe.items():
        if not (d.commodity == code).any():
            print(f"skip {code}: not in input file"); continue
        px, vol, tk = wide(d, code) if d[d.commodity == code].generic_index.nunique() >= 3 else (None, None, None)
        if px is None or len(px) < 300:
            print(f"skip {code}: too little data (fewer than 3 tenors or <300 days)"); continue
        sw = generic_switch_dates(px, tk, code)
        sw_ok = check_switches(px, sw)
        df = build_symbol(px, vol, sw)
        df.index.name = "date"
        df.to_csv(os.path.join(out, f"{sym}.csv"))
        yrs = (df.index[-1] - df.index[0]).days / 365.25
        meta[sym] = {"bbg": code, "point_value_usd": pv, "category": cat,
                     "start": str(df.index[0].date()), "end": str(df.index[-1].date()),
                     "n_days": len(df), "rolls_per_year": round(int(df.roll.sum()) / yrs, 1)}
        print(f"{sym:4s} ({code:3s}) {meta[sym]['start']} -> {meta[sym]['end']}  n={len(df)}  "
              f"rolls/yr={meta[sym]['rolls_per_year']}  switches={len(sw)}  curve-shift-confirmed={sw_ok:.0%}")
        meta[sym]["switch_check"] = round(sw_ok, 3)
    json.dump(meta, open(os.path.join(out, "meta.json"), "w"), indent=2)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
