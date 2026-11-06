"""Beta / sigma / half-life stability diagnostic for the CB/CSC and CSC/ZO V1 runs (T6).

Post-hoc, read-only. It rebuilds each walk-forward fit of the V1 run from the same
input prices and the repo's own estimator (``src.stats.johansen_calc.run_johansen_test``,
spread = log A - beta * log B), checks every refit against V1's ``estimation_audit.csv``,
and then asks three questions per pair:

1. How do beta, sigma and the in-sample half-life move across windows?
2. Is a given fit (default: CSC/ZO trade 2, the 2025-06-30 fit) an outlier?
   - robust z of log(beta) against the other windows (median / MAD);
   - window-shift sensitivity: refit with the 200-bar window ending k bars
     earlier/later (k = -shift..+shift), same estimator;
3. Is it linked to a roll or a price jump inside the 200-bar training window?
   - front rolls of each leg (``roll_schedule.csv``) that fall inside the window,
     with the adjusted vs raw (same-contract) return on the roll date;
   - the largest |d log price| days of each leg and whether they are roll dates;
   - a jump-neutralised refit: zero the top-N |d log| days of each leg (rebuilding
     the log level path) and refit;
   - a roll-consistent refit (needs --dated-bars): on every front-roll date in the
     window, replace the adjusted series' roll-day return with the NEW contract's own
     close-to-close return (from the dated-contract bars) and refit.

Nothing under src/** is modified; the src estimator is imported only.

Usage:
  python scripts/beta_stability_diagnostic.py \
    --v1-dir <V1 output dir> --prices-dir <continuous dir> \
    --config src/config/replication/pdf14_cb_csc_zo_v1.json --out-dir <dir>
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")  # statsmodels ComplexWarning / pandas deprecation noise
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, _ROOT)

from src.engine.data.loader import align_pair, read_price_df  # noqa: E402
from src.stats.johansen_calc import _compute_alpha_and_half_life, run_johansen_test  # noqa: E402


def stage(prices_dir: str, sym_a: str, sym_b: str, cfg: dict) -> pd.DataFrame:
    """Same staging as scripts/replicate_pairs.py::_stage_inputs (close only)."""
    da, db = align_pair(read_price_df(prices_dir, sym_a), read_price_df(prices_dir, sym_b))
    if cfg.get("drop_weekend_rows", True):
        wk = da.index.dayofweek >= 5
        da, db = da[~wk], db[~wk]
    t0, t1 = pd.Timestamp(cfg["evaluation_start"]), pd.Timestamp(cfg["evaluation_end"])
    warm = int(cfg["warmup_observations"])
    pre = np.flatnonzero(da.index < t0)
    keep = np.zeros(len(da), dtype=bool)
    keep[pre[-warm:]] = True
    keep |= (da.index >= t0) & (da.index <= t1)
    return pd.DataFrame({"A": da["Close"][keep].values, "B": db["Close"][keep].values},
                        index=da.index[keep])


def fit(pa: np.ndarray, pb: np.ndarray, cv_level: int) -> dict:
    """Replicates EstimationMixin._estimate (Johansen branch + OLS fallback)."""
    res = run_johansen_test(pd.DataFrame({"A": pa, "B": pb}), log_prices=True, cv_level=cv_level)
    la, lb = np.log(pa), np.log(pb)
    ols_beta = float(np.cov(la, lb)[0, 1] / np.cov(la, lb)[1, 1])
    out = {"ols_beta": abs(ols_beta), "corr_log": float(np.corrcoef(la, lb)[0, 1]),
           "std_log_a": float(np.std(la, ddof=1)), "std_log_b": float(np.std(lb, ddof=1))}
    cv = res.get("coint_vector") if res else None
    if not cv or len(cv) < 2 or abs(cv[0]) < 1e-12:
        beta, ok, method = abs(ols_beta), False, "ols_fallback"
        out.update(trace_stat=np.nan, cv_95=np.nan, cv0=np.nan, cv1=np.nan)
    else:
        beta, method = abs(-cv[1] / cv[0]), "johansen"
        ok = bool(res.get("is_cointegrated", False))
        out.update(trace_stat=res["trace_stat"], cv_95=res["cv_95"], cv0=cv[0], cv1=cv[1])
    spread = la - beta * lb
    hl = _compute_alpha_and_half_life(pd.DataFrame({"a": la, "b": lb}), [1.0, -beta])
    out.update(beta=beta, mu=float(np.mean(spread)), sigma=float(np.std(spread, ddof=1)),
               johansen_ok=ok, method=method, is_alpha=hl["alpha"], is_half_life=hl["half_life"])
    # spread variance share explained by the beta*logB leg: near 1 => "spread" is mostly leg B
    out["share_var_from_b"] = float(np.var(beta * lb, ddof=1) / np.var(spread, ddof=1))
    return out


def rolling_hl(pa: np.ndarray, pb: np.ndarray, beta: float, window: int) -> float | None:
    la, lb = np.log(pa[-window:]), np.log(pb[-window:])
    return _compute_alpha_and_half_life(pd.DataFrame({"a": la, "b": lb}), [1.0, -beta])["half_life"]


def neutralise(p: np.ndarray, top: int) -> tuple[np.ndarray, list[int]]:
    """Zero the top-N |d log p| days and rebuild the level path from p[0]."""
    r = np.diff(np.log(p))
    idx = list(np.argsort(-np.abs(r))[:top])
    r2 = r.copy()
    r2[idx] = 0.0
    return np.exp(np.concatenate([[math.log(p[0])], math.log(p[0]) + np.cumsum(r2)])), idx


def load_dated(path: str | None, symbols: set[str]) -> dict:
    """{raw_symbol: Series(close indexed by source date)} for the needed contracts."""
    if not path:
        return {}
    d = pd.read_csv(path, usecols=["ts_event", "raw_symbol", "close"])
    d = d[d["raw_symbol"].isin(symbols)]
    d["date"] = pd.to_datetime(d["ts_event"].str[:10])
    return {k: g.set_index("date")["close"].sort_index() for k, g in d.groupby("raw_symbol")}


def contract_ret(dated: dict, sym: str, d0, d1) -> float:
    s = dated.get(sym)
    if s is None or d0 not in s.index or d1 not in s.index:
        return float("nan")
    return math.log(s.loc[d1] / s.loc[d0])


def roll_consistent(seg: np.ndarray, dates: pd.DatetimeIndex, rr: pd.DataFrame, dated: dict) -> tuple[np.ndarray, int]:
    """Replace roll-day returns by the new contract's own return; rebuild the level path."""
    r = np.diff(np.log(seg))
    n_rep = 0
    for x in rr.itertuples():
        if x.roll_date not in dates:
            continue
        i = dates.get_loc(x.roll_date)
        if i == 0:
            continue
        nr = contract_ret(dated, x.new_contract, dates[i - 1], dates[i])
        if nr == nr:
            r[i - 1] = nr
            n_rep += 1
    return np.exp(np.concatenate([[math.log(seg[0])], math.log(seg[0]) + np.cumsum(r)])), n_rep


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--v1-dir", required=True)
    ap.add_argument("--prices-dir", required=True)
    ap.add_argument("--config", default=os.path.join(_ROOT, "src/config/replication/pdf14_cb_csc_zo_v1.json"))
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--dated-bars", default=None, help="eligible_dated_contract_bars.csv.gz (roll-consistent refit)")
    ap.add_argument("--shift", type=int, default=10, help="window-end shift range in bars (+/-)")
    ap.add_argument("--top-jumps", type=int, default=3)
    ap.add_argument("--focus", default="CSCZO:2025-06-30", help="PAIR:fit_date to examine in detail")
    a = ap.parse_args()

    cfg = json.load(open(a.config))
    p = cfg["params"]
    ins, cvl, rw = int(p["in_sample"]), int(p["johansen_cv"]), int(p["rolling_window_days"])
    os.makedirs(a.out_dir, exist_ok=True)
    rolls = pd.read_csv(os.path.join(a.prices_dir, "roll_schedule.csv"), parse_dates=["roll_date"])
    rolls = rolls[rolls["series"] == "front"]
    focus_pair, focus_date = a.focus.split(":")
    syms = {s for pr in cfg["pairs"] for s in pr["assets"]}
    rolls = rolls[rolls["symbol"].isin(syms)]
    dated = load_dated(a.dated_bars, set(rolls["old_contract"]) | set(rolls["new_contract"]))

    win_rows, shift_rows, roll_rows, jump_rows, nt_rows = [], [], [], [], []
    for pair in cfg["pairs"]:
        name, (sa, sb) = pair["name"], pair["assets"]
        df = stage(a.prices_dir, sa, sb, cfg)
        raw = {s: pd.read_csv(os.path.join(a.prices_dir, f"{s}_unadjusted.csv"), parse_dates=["date"])
               .set_index("date") for s in (sa, sb)}
        audit = pd.read_csv(os.path.join(a.v1_dir, name, "estimation_audit.csv"))
        sizing = pd.read_csv(os.path.join(a.v1_dir, name, "sizing_audit.csv"))
        A, B = df["A"].values, df["B"].values
        for _, r in audit.iterrows():
            n = int(r["bar_number"])
            assert str(df.index[n - 1].date()) == r["date"], (name, n, r["date"])
            f = fit(A[n - ins:n], B[n - ins:n], cvl)
            f["rolling_half_life_at_fit"] = rolling_hl(A[:n], B[:n], f["beta"], rw)
            w0, w1 = df.index[n - ins], df.index[n - 1]
            row = {"pair": name, "fit_date": r["date"], "bar": n, "window_start": str(w0.date()),
                   "window_end": str(w1.date()), "audit_beta": r["beta"], "audit_sigma": r["sigma"],
                   "audit_johansen_ok": r["johansen_ok"],
                   "beta_match": bool(np.isclose(f["beta"], r["beta"], rtol=1e-12, atol=0)),
                   "sigma_match": bool(np.isclose(f["sigma"], r["sigma"], rtol=1e-12, atol=0)), **f}
            # trades whose signal used this fit
            nxt = audit["date"][audit["bar_number"] > n].min()
            used = sizing[(sizing["signal_date"] >= r["date"]) &
                          ((sizing["signal_date"] < nxt) if isinstance(nxt, str) else True)]
            row["v1_signals_using_fit"] = ";".join(
                f"{s.signal_date}(qty {int(s.qty_a)}/{int(s.qty_b)})" for s in used.itertuples())
            win_rows.append(row)
            # window-shift sensitivity
            for k in range(-a.shift, a.shift + 1):
                m = n + k
                if m - ins < 0 or m > len(df):
                    continue
                g = fit(A[m - ins:m], B[m - ins:m], cvl)
                shift_rows.append({"pair": name, "fit_date": r["date"], "shift": k,
                                   "window_end": str(df.index[m - 1].date()), "beta": g["beta"],
                                   "sigma": g["sigma"], "trace_stat": g["trace_stat"],
                                   "johansen_ok": g["johansen_ok"], "is_half_life": g["is_half_life"]})
            # rolls inside the training window
            for s, leg in ((sa, "A"), (sb, "B")):
                rr = rolls[(rolls["symbol"] == s) & (rolls["roll_date"] >= w0) & (rolls["roll_date"] <= w1)]
                adj = df[leg]
                for x in rr.itertuples():
                    d = x.roll_date
                    if d not in adj.index or adj.index.get_loc(d) == 0:
                        continue
                    i = adj.index.get_loc(d)
                    prev = adj.index[i - 1]
                    adj_r = math.log(adj.iloc[i] / adj.iloc[i - 1])
                    rw_ = raw[s]
                    roll_rows.append({"pair": name, "fit_date": r["date"], "leg": s,
                                      "roll_date": str(d.date()), "old": x.old_contract,
                                      "new": x.new_contract, "ratio": x.ratio,
                                      "bars_before_window_end": int(adj.index.get_loc(w1) - i),
                                      "adj_log_ret": adj_r,
                                      "old_contract_log_ret": contract_ret(dated, x.old_contract, prev, d),
                                      "new_contract_log_ret": contract_ret(dated, x.new_contract, prev, d),
                                      "raw_front_prev": rw_.loc[prev, "raw_symbol"],
                                      "raw_front_day": rw_.loc[d, "raw_symbol"],
                                      "raw_front_volume_day": rw_.loc[d, "volume"]})
            # largest jumps in the window and jump-neutralised refit
            nt = {"pair": name, "fit_date": r["date"], "beta": f["beta"]}
            for s, leg, P in ((sa, "A", A), (sb, "B", B)):
                seg = P[n - ins:n]
                rets = np.diff(np.log(seg))
                rdates = df.index[n - ins + 1:n]
                rd = set(rolls[rolls["symbol"] == s]["roll_date"])
                for j in np.argsort(-np.abs(rets))[:a.top_jumps]:
                    jump_rows.append({"pair": name, "fit_date": r["date"], "leg": s,
                                      "date": str(rdates[j].date()), "log_ret": rets[j],
                                      "abs_z_vs_window": abs(rets[j] - rets.mean()) / rets.std(ddof=1),
                                      "is_roll_date": rdates[j] in rd})
            na, _ = neutralise(A[n - ins:n], a.top_jumps)
            nb, _ = neutralise(B[n - ins:n], a.top_jumps)
            nt["beta_neutral_A"] = fit(na, B[n - ins:n], cvl)["beta"]
            nt["beta_neutral_B"] = fit(A[n - ins:n], nb, cvl)["beta"]
            g = fit(na, nb, cvl)
            nt["beta_neutral_both"], nt["johansen_ok_neutral_both"] = g["beta"], g["johansen_ok"]
            if dated:
                wd = df.index[n - ins:n]
                ca, ka = roll_consistent(A[n - ins:n], wd, rolls[rolls["symbol"] == sa], dated)
                cb, kb = roll_consistent(B[n - ins:n], wd, rolls[rolls["symbol"] == sb], dated)
                g = fit(ca, cb, cvl)
                nt.update(beta_roll_consistent=g["beta"], sigma_roll_consistent=g["sigma"],
                          johansen_ok_roll_consistent=g["johansen_ok"],
                          trace_roll_consistent=g["trace_stat"], roll_days_replaced=ka + kb)
            nt_rows.append(nt)

    W = pd.DataFrame(win_rows)
    # robust outlier score of log(beta) against the other windows of the same pair
    W["robust_z_logbeta_vs_others"] = np.nan
    for name, g in W.groupby("pair"):
        lb = np.log(g["beta"])
        for i in g.index:
            o = lb.drop(i)
            mad = 1.4826 * np.median(np.abs(o - np.median(o)))
            W.loc[i, "robust_z_logbeta_vs_others"] = (lb[i] - np.median(o)) / mad if mad > 0 else np.nan
        W.loc[g.index, "beta_rank_desc"] = g["beta"].rank(ascending=False).astype(int)
    S, R, J, N = map(pd.DataFrame, (shift_rows, roll_rows, jump_rows, nt_rows))
    for nm, d in (("windows", W), ("window_shift", S), ("rolls_in_window", R),
                  ("top_jumps", J), ("jump_neutral_refit", N)):
        d.to_csv(os.path.join(a.out_dir, f"{nm}.csv"), index=False)

    pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_colwidth", 60)
    print("All refits reproduce V1 audit beta:", bool(W["beta_match"].all()),
          " sigma:", bool(W["sigma_match"].all()))
    cols = ["pair", "fit_date", "window_start", "beta", "sigma", "is_half_life",
            "rolling_half_life_at_fit", "trace_stat", "cv_95", "johansen_ok", "ols_beta",
            "std_log_a", "std_log_b", "share_var_from_b", "robust_z_logbeta_vs_others",
            "v1_signals_using_fit"]
    print(W[cols].to_string(index=False))
    print("\nWindow-shift beta range per fit (k = -%d..+%d):" % (a.shift, a.shift))
    print(S.groupby(["pair", "fit_date"]).agg(beta_min=("beta", "min"), beta_med=("beta", "median"),
                                              beta_max=("beta", "max"),
                                              n_johansen_ok=("johansen_ok", "sum"),
                                              n=("beta", "size")).to_string())
    print(f"\nFocus {a.focus}:")
    print(S[(S["pair"] == focus_pair) & (S["fit_date"] == focus_date)].to_string(index=False))
    print(R[(R["pair"] == focus_pair) & (R["fit_date"] == focus_date)].to_string(index=False))
    print(J[(J["pair"] == focus_pair) & (J["fit_date"] == focus_date)].to_string(index=False))
    print(N.to_string(index=False))
    print("\nOutputs:", os.path.abspath(a.out_dir))


if __name__ == "__main__":
    main()
