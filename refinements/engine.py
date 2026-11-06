"""
Stand-alone re-implementation of the statsArb WFA pairs strategy.

The trading logic is a line-by-line port of
    src/strategies/base/{lifecycle,estimation,signals,stop_loss,position}.py
    src/stats/johansen_calc.py, src/engine/data/{halflife,math_utils}.py
    src/analysis/metrics.py
NautilusTrader (order matching / account) is replaced by a simple daily
mark-to-market ledger, because nautilus_trader could not be installed here.

Execution settings (ExecCfg) let us switch between
  * "as_coded"  : what the original code actually does
                  (fill at the signal bar's close, $2/contract, NO slippage
                   because PerContractFeeModel ignores the instrument taker fee,
                   no roll cost, size on back-adjusted prices)
  * stricter variants (next-day fill, slippage, roll costs, leverage cap ...)
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field
import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import adfuller
from statsmodels.tsa.vector_ar.vecm import coint_johansen


# ───────────────────────────── ported stats helpers ──────────────────────────
def run_adf(series):
    s = pd.Series(series).dropna()
    p = adfuller(s, autolag="AIC")[1]
    return {"p_value": p, "is_stationary": p < 0.05}


def is_i1(series):
    return (not run_adf(series)["is_stationary"]) and run_adf(pd.Series(series).diff().dropna())["is_stationary"]


def alpha_half_life(log_mat: np.ndarray, vec) -> tuple[float, float | None]:
    spread = log_mat @ np.asarray(vec, dtype=float)
    y = np.diff(spread)
    X = np.column_stack([spread[:-1], np.ones(len(y))])
    try:
        coef, *_ = np.linalg.lstsq(X, y, rcond=None)
        a = float(coef[0])
    except Exception:
        return float("nan"), None
    return a, (round(-math.log(2) / a, 2) if a < 0 else None)


def run_johansen(log_df: pd.DataFrame, cv_level=95) -> dict:
    df = log_df.dropna()
    if len(df) < 50:
        return {}
    try:
        res = coint_johansen(df, det_order=0, k_ar_diff=1)
    except Exception as e:
        return {"error": str(e)}
    trace = float(res.lr1[0]); cv = {90: res.cvt[0, 0], 95: res.cvt[0, 1], 99: res.cvt[0, 2]}
    out = {"trace_stat": trace, "cv": float(cv[cv_level]), "is_cointegrated": trace > cv[cv_level],
           "coint_vector": [float(np.real(v)) for v in res.evec[:, 0]], "half_life": None}
    if out["is_cointegrated"]:
        out["alpha"], out["half_life"] = alpha_half_life(df.values, out["coint_vector"])
    return out


def compute_metrics(equity: pd.Series, trading_days=252) -> dict:
    equity = equity.dropna()
    rets = equity.pct_change().dropna()
    if len(rets) < 2:
        return {}
    tot = equity.iloc[-1] / equity.iloc[0] - 1
    yrs = len(rets) / trading_days
    cagr = max(0.0, 1 + tot) ** (1 / yrs) - 1
    vol = rets.std(ddof=1) * np.sqrt(trading_days)
    sharpe = rets.mean() / rets.std(ddof=1) * np.sqrt(trading_days) if rets.std() > 0 else 0.0
    dd = (equity / equity.cummax() - 1).min()
    return {"start": str(equity.index[0].date()), "end": str(equity.index[-1].date()),
            "total_return": tot, "cagr": cagr, "ann_vol": vol, "sharpe": sharpe,
            "max_drawdown": dd, "calmar": cagr / abs(dd) if dd < 0 else np.nan}


# ───────────────────────────── configuration ─────────────────────────────────
@dataclass
class StratCfg:                      # = backtest_params_future.json
    in_sample: int = 200
    out_of_sample: int = 50
    johansen_filter: bool = False
    johansen_cv: int = 95
    entry_z: float = 2.0
    exit_z: float = 0.5
    stop_loss_z: float = 4.0
    risk_pct: float = 0.03
    max_holding_period_days: int = 40
    halflife_filter_enabled: bool = True
    rolling_window_days: int = 20
    max_halflife_days: int = 15
    integer_qty: bool = True
    # ---- Task 3 refinements (defaults = original behaviour) ----
    hedge_mode: str = "johansen"     # "johansen" | "unit" (beta = 1, no gate) | "unit_gated" (beta = 1, Johansen gate kept)
    min_sigma: float = 0.0           # cost filter: skip spreads whose IS sigma (log units) is below this
    sizing: str = "risk_pct"         # "risk_pct" (original) | "vol_target"
    vol_target_ann: float = 0.02     # per-position annualised PnL vol as a fraction of NAV (vol_target sizing)


@dataclass
class ExecCfg:
    fee_per_contract: float = 2.0
    slippage_pct: float = 0.0        # fraction of traded notional per side
    fill_next_day: bool = False      # False = fill at the signal bar's close (as coded)
    roll_cost: bool = False          # charge fees+slippage to roll open legs
    size_on_raw: bool = False        # size contracts on the real (unadjusted) price
    max_gross_leverage: float = 0.0  # 0 = unlimited (as coded)
    max_pos_per_symbol: int = 0      # 0 = unlimited; else max concurrent open pairs sharing a symbol
    stale_b_pairs: tuple = ()        # emulate NautilusTrader bug: leg B read from cache = previous day's bar,
                                     # and B market orders fill at that stale price (see verify_vs_nautilus.py)
    name: str = "as_coded"


# ───────────────────────────── strategy (one pair) ───────────────────────────
class PairStrategy:
    def __init__(self, name, leg_a, leg_b, cfg: StratCfg):
        self.name, self.leg_a, self.leg_b, self.c = name, leg_a, leg_b, cfg
        self.pa, self.pb = [], []
        self.beta = self.mu = self.sigma = None
        self.johansen_ok = True
        self.tranches = 0; self.spread_dir = 0; self.open_date = None
        self.prev_z = 0.0; self.cooling = False; self.cool_sign = 0
        self.beta_stale = False; self.cur_n = 0
        self.qty_a = self.qty_b = 0.0          # signed contracts
        self.signals = []; self.zs = {}
        self.sd_daily = None; self.allowed = None   # allowed: set of dates on which entries are permitted

    # EstimationMixin._estimate
    def _estimate(self, n):
        c = self.c
        pa = np.array(self.pa[n - c.in_sample:n]); pb = np.array(self.pb[n - c.in_sample:n])
        res = run_johansen(pd.DataFrame({"A": np.log(pa), "B": np.log(pb)}), c.johansen_cv)
        cv = res.get("coint_vector") if res else None
        if c.hedge_mode in ("unit", "unit_gated"):
            cv = None
            la, lb = np.log(pa), np.log(pb)
            sp = la - lb
            self.beta, self.mu, self.sigma = 1.0, float(sp.mean()), float(sp.std(ddof=1))
            self.sd_daily = float(np.std(np.diff(sp), ddof=1)); self.johansen_ok = True
            if c.hedge_mode == "unit_gated" and c.johansen_filter:   # keep the Johansen gate, fixed beta = 1
                res = run_johansen(pd.DataFrame({"A": la, "B": lb}), c.johansen_cv)
                self.johansen_ok = bool(res.get("is_cointegrated", False)) if res else False
            return
        if not cv or abs(cv[0]) < 1e-12:                       # OLS fallback
            la, lb = np.log(pa), np.log(pb)
            beta = abs(np.cov(la, lb)[0, 1] / np.cov(la, lb)[1, 1])
            sp = la - beta * lb
            self.johansen_ok = False
        else:
            self.johansen_ok = True
            beta = abs(-cv[1] / cv[0])
            sp = np.log(pa) - beta * np.log(pb)
        self.beta, self.mu, self.sigma = beta, float(sp.mean()), float(sp.std(ddof=1))
        self.sd_daily = float(np.std(np.diff(sp), ddof=1))
        if cv and c.johansen_filter and not res.get("is_cointegrated", False):
            self.johansen_ok = False

    def _halflife(self):
        c = self.c
        if not c.halflife_filter_enabled or len(self.pa) < c.rolling_window_days or self.beta is None:
            return False, False, None
        la = np.log(self.pa[-c.rolling_window_days:]); lb = np.log(self.pb[-c.rolling_window_days:])
        a, hl = alpha_half_life(np.column_stack([la, lb]), [1.0, -self.beta])
        return True, (a is not None and a < 0), hl

    # LifecycleMixin._process_wfa_bar + SignalExecutionMixin._execute_signal
    def on_bar(self, date, price_a, price_b, nav):
        """Returns list of actions: ('enter', dir, qa, qb) | ('exit', reason)."""
        c = self.c
        self.pa.append(price_a); self.pb.append(price_b)
        n = len(self.pa); oos = n - c.in_sample
        if oos < 0:
            return []
        self.cur_n = n
        acts = []
        if oos % c.out_of_sample == 0:
            if self.tranches:
                self.beta_stale = True
            else:
                self._estimate(n); self.beta_stale = False
        if self.beta is None:
            return []
        z = (math.log(price_a) - self.beta * math.log(price_b) - self.mu) / self.sigma if self.sigma > 1e-10 else 0.0
        self.zs[date] = z
        acts = self._execute(z, price_a, price_b, nav, date)
        self.prev_z = z
        return acts

    def _exit(self, date, z, reason):
        self.signals.append({"date": date, "action": reason, "z": z})
        self.tranches = 0; self.spread_dir = 0; self.open_date = None
        if self.beta_stale and self.cur_n > 0:
            self._estimate(self.cur_n); self.beta_stale = False
        return [("exit", reason)]

    def _execute(self, z, pa, pb, nav, date):
        c = self.c; absz = abs(z)
        suff, mr, hl = self._halflife()
        if self.tranches and c.stop_loss_z and absz > c.stop_loss_z:          # 1 stop
            a = self._exit(date, z, "stop_loss"); self.cooling = True; self.cool_sign = 1 if z > 0 else -1
            return a
        if self.tranches and c.max_holding_period_days > 0 and self.open_date is not None:   # 2 max hold
            if (date - self.open_date).days >= c.max_holding_period_days:
                return self._exit(date, z, "max_holding_period")
        if self.cooling:                                                      # 3 cooldown
            if z * self.cool_sign <= 0.0:
                self.cooling = False
            else:
                return []
        if self.tranches and self.spread_dir * z >= -c.exit_z:               # 4 exit
            return self._exit(date, z, "exit")
        if not self.johansen_ok:                                              # 5 guards
            return []
        if self.allowed is not None and date not in self.allowed:
            return []
        if c.min_sigma and (self.sigma is None or self.sigma < c.min_sigma):
            return []
        if c.halflife_filter_enabled:
            if suff and not mr:
                return []
            if c.max_halflife_days > 0 and hl is not None and hl >= c.max_halflife_days:
                return []
        if self.tranches:
            return []
        if c.stop_loss_z and absz > c.stop_loss_z:
            return []
        if self.prev_z > c.entry_z and z < c.entry_z:                         # 6 crossover
            if z <= c.exit_z:
                return []
            d = -1
        elif self.prev_z < -c.entry_z and z >= -c.entry_z:
            if z >= -c.exit_z:
                return []
            d = 1
        else:
            return []
        self.signals.append({"date": date, "action": "long_spread" if d > 0 else "short_spread", "z": z})
        self.tranches = 1; self.spread_dir = d; self.open_date = date
        return [("enter", d)]


# ───────────────────────────── portfolio engine ──────────────────────────────
class Portfolio:
    """Runs N pair strategies on one shared account (= run_portfolio_backtest)."""

    def __init__(self, pairs, data, meta, scfg: StratCfg, ecfg: ExecCfg, cash=10_000_000.0,
                 trade_start=None):
        self.pairs, self.data, self.meta, self.s, self.e = pairs, data, meta, scfg, ecfg
        self.cash0 = cash; self.trade_start = pd.Timestamp(trade_start) if trade_start else None

    def _leg(self, leg):
        sym, col = leg                                        # col: 'front' | 'back'
        df = self.data[sym]
        return df[f"{col}_adj"], df[f"{col}_raw"], df["roll"], self.meta[sym]["point_value_usd"]

    def run(self):
        s, e = self.s, self.e
        legs = {}
        for p in self.pairs:
            for leg in (p["a"], p["b"]):
                legs[leg] = self._leg(leg)
        strats = {p["name"]: PairStrategy(p["name"], p["a"], p["b"], s) for p in self.pairs}
        all_dates = sorted(set().union(*[set(legs[l][0].index) for l in legs]))
        # common dates per pair
        pair_dates = {p["name"]: set(legs[p["a"]][0].index) & set(legs[p["b"]][0].index) for p in self.pairs}
        pos = {(n, l): 0.0 for n in strats for l in (strats[n].leg_a, strats[n].leg_b)}
        last_px = {}
        equity = self.cash0; eq_curve = {}; costs_total = 0.0; gross_lev = {}
        pending = []                                          # (pair, action) for next-day fills
        trades = []; open_tr = {}
        pnl_by_pair = {n: 0.0 for n in strats}

        def price(l, d, raw=False):
            ser = legs[l][1] if raw else legs[l][0]
            return ser.get(d, np.nan)

        stale = set(e.stale_b_pairs)
        def prev_price(l, d, raw=False):
            ser = legs[l][1] if raw else legs[l][0]
            i = ser.index.searchsorted(d) - 1
            return ser.iloc[i] if i >= 0 else np.nan

        def trade(pname, leg, dq, d):
            nonlocal equity, costs_total
            px_adj = price(leg, d); px_raw = price(leg, d, raw=True)
            pv = legs[leg][3]
            px = px_raw if e.size_on_raw else px_adj
            cost = abs(dq) * e.fee_per_contract + abs(dq) * px * pv * e.slippage_pct
            equity -= cost; costs_total += cost; pnl_by_pair[pname] -= cost
            if pname in stale and leg == strats[pname].leg_b and not e.fill_next_day:
                # filled at yesterday's (stale) price but marked at today's close
                gift = dq * (px_adj - prev_price(leg, d)) * pv
                equity += gift; pnl_by_pair[pname] += gift
            pos[(pname, leg)] += dq
            if pname in open_tr:
                open_tr[pname]["cost"] += cost

        def do_actions(pname, acts, d, nav):
            st = strats[pname]
            for act in acts:
                if act[0] == "exit":
                    for leg in (st.leg_a, st.leg_b):
                        q = pos[(pname, leg)]
                        if abs(q) > 1e-12:
                            trade(pname, leg, -q, d)
                    if pname in open_tr:
                        t = open_tr.pop(pname); t["exit"] = d; t["reason"] = act[1]
                        t["pnl"] = pnl_by_pair[pname] - t["pnl0"]; trades.append(t)
                else:
                    dirn = act[1]
                    pa_s = price(st.leg_a, d, raw=e.size_on_raw)
                    pb_s = (prev_price(st.leg_b, d, raw=e.size_on_raw) if (pname in stale and not e.fill_next_day)
                            else price(st.leg_b, d, raw=e.size_on_raw))
                    if np.isnan(pa_s) or np.isnan(pb_s):
                        continue
                    if e.max_pos_per_symbol > 0:
                        syms = {st.leg_a[0], st.leg_b[0]}
                        busy = sum(1 for n2, s2 in strats.items() if n2 != pname and s2.tranches
                                   and abs(pos[(n2, s2.leg_a)]) > 0 and syms & {s2.leg_a[0], s2.leg_b[0]})
                        if busy >= e.max_pos_per_symbol:
                            st.tranches = 0; st.spread_dir = 0; st.open_date = None
                            continue
                    if s.sizing == "vol_target" and st.sd_daily:
                        notional = min(nav * s.vol_target_ann / math.sqrt(252) / st.sd_daily, 100_000_000)
                    else:
                        stop_dist = s.stop_loss_z - s.entry_z
                        notional = min(nav * s.risk_pct / (stop_dist * st.sigma), 100_000_000)
                    qa = notional / (pa_s * legs[st.leg_a][3]); qb = notional * abs(st.beta) / (pb_s * legs[st.leg_b][3])
                    if not (np.isfinite(qa) and np.isfinite(qb)):
                        st.tranches = 0; st.spread_dir = 0; st.open_date = None
                        continue
                    if s.integer_qty:
                        qa, qb = float(round(qa)), float(round(qb))
                        if qa < 1 or qb < 1:
                            st.signals.append({"date": d, "action": "skipped_sub1", "z": np.nan})
                            st.tranches = 0; st.spread_dir = 0; st.open_date = None
                            continue
                    if e.max_gross_leverage > 0:
                        gross_now = sum(abs(q) * price(l, d, e.size_on_raw) * legs[l][3] for (n, l), q in pos.items()
                                        if abs(q) > 0 and not np.isnan(price(l, d)))
                        add = qa * pa_s * legs[st.leg_a][3] + qb * pb_s * legs[st.leg_b][3]
                        if (gross_now + add) > e.max_gross_leverage * nav:
                            scale = max(0.0, (e.max_gross_leverage * nav - gross_now) / add)
                            qa, qb = math.floor(qa * scale), math.floor(qb * scale)
                            if qa < 1 or qb < 1:
                                st.tranches = 0; st.spread_dir = 0; st.open_date = None
                                continue
                    open_tr[pname] = {"pair": pname, "entry": d, "dir": dirn, "qa": qa, "qb": qb,
                                      "notional_a": qa * pa_s * legs[st.leg_a][3], "nav": nav,
                                      "pnl0": pnl_by_pair[pname], "cost": 0.0}
                    trade(pname, st.leg_a, dirn * qa, d)
                    trade(pname, st.leg_b, -dirn * qb, d)

        for d in all_dates:
            # 1. mark to market (return of held contract; level = adj or raw price of yesterday)
            for (pname, leg), q in pos.items():
                if abs(q) < 1e-12:
                    continue
                adj = legs[leg][0]
                if d not in adj.index or leg not in last_px:
                    continue
                pa_prev, raw_prev = last_px[leg]
                r = adj[d] / pa_prev - 1
                lvl = raw_prev if e.size_on_raw else pa_prev
                pnl = q * lvl * r * legs[leg][3]
                equity += pnl; pnl_by_pair[pname] += pnl
                # roll cost: close old + open new contract
                if e.roll_cost and bool(legs[leg][2].get(d, False)):
                    px = price(leg, d, raw=e.size_on_raw)
                    if not np.isfinite(px):
                        px = adj[d]
                    c = 2 * abs(q) * (e.fee_per_contract + px * legs[leg][3] * e.slippage_pct)
                    equity -= c; costs_total += c; pnl_by_pair[pname] -= c
                    if pname in open_tr:
                        open_tr[pname]["cost"] += c
            for leg in legs:
                if d in legs[leg][0].index:
                    last_px[leg] = (legs[leg][0][d], legs[leg][1][d])
            # 2. fill yesterday's pending orders at today's close
            if e.fill_next_day and pending:
                still = []
                for pname, acts, nav in pending:
                    st = strats[pname]
                    if d in pair_dates[pname]:          # both legs trade today
                        do_actions(pname, acts, d, equity)
                    else:
                        still.append((pname, acts, nav))
                pending = still
            # 3. strategies
            for p in self.pairs:
                pname = p["name"]
                if d not in pair_dates[pname]:
                    continue
                st = strats[pname]
                pa = price(st.leg_a, d)
                pb = prev_price(st.leg_b, d) if pname in stale else price(st.leg_b, d)
                if not (pa > 0 and pb > 0):
                    continue
                acts = st.on_bar(d, pa, pb, equity)
                if self.trade_start is not None and d < self.trade_start:
                    # warm-up only: let the state machine run but block entries
                    acts = [a for a in acts if a[0] == "exit"]
                    if not acts and st.tranches:
                        st.tranches = 0; st.spread_dir = 0; st.open_date = None
                if acts:
                    if e.fill_next_day:
                        pending.append((pname, acts, equity))
                    else:
                        do_actions(pname, acts, d, equity)
            gross = sum(abs(q) * last_px[l][0 if not e.size_on_raw else 1] * legs[l][3]
                        for (n, l), q in pos.items() if abs(q) > 0 and l in last_px)
            gross_lev[d] = gross / equity if equity > 0 else np.nan
            assert np.isfinite(equity), f"non-finite equity on {d}"
            eq_curve[d] = equity
        # flatten at end (on_stop)
        for pname in list(open_tr):
            t = open_tr.pop(pname); t["exit"] = all_dates[-1]; t["reason"] = "end_of_backtest"
            t["pnl"] = pnl_by_pair[pname] - t["pnl0"]; trades.append(t)
        eq = pd.Series(eq_curve).sort_index()
        return {"equity": eq, "trades": pd.DataFrame(trades), "strats": strats,
                "costs": costs_total, "gross_leverage": pd.Series(gross_lev).sort_index(),
                "pnl_by_pair": pnl_by_pair}
