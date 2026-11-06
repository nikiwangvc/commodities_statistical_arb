"""Research audit of two futures pairs. NOT the original NautilusTrader engine.
Baseline mirrors earlier research proxy; audited mode uses signed Johansen hedge ratio,
roll restrictions and explicit caution about unverified fills.
"""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from johansen_np import coint_johansen

SCALE = {'CSC': 1.0, 'ZO': 0.01, 'CT': 0.01}      # quote -> USD per unit
CASH_SETTLED = {'CSC'}
# repository root: research/ct_csc_zo_final/code/../../..
REPO = Path(__file__).resolve().parents[3]
CFG_PATH = REPO / 'src/config/backtest_params_future.json'
if not CFG_PATH.is_file():
    CFG_PATH = Path(__file__).resolve().parents[1] / 'config_snapshot.json'
CFG = json.loads(CFG_PATH.read_text())


# ---------------------------------------------------------------- data
def load_raw(data_dir, sym):
    df = pd.read_csv(Path(data_dir) / f'{sym}_dated.csv.gz')
    df['date'] = pd.to_datetime(df['ts_event'], utc=True).dt.normalize().dt.tz_localize(None)
    df['expiry'] = pd.to_datetime(df['expiration'], utc=True).dt.tz_localize(None)
    act = pd.to_datetime(df['activation'], utc=True).dt.tz_localize(None)
    df['activation_missing'] = act.isna()
    df['activation_dt'] = act.fillna(pd.Timestamp('1970-01-01'))     # CT has no activation dates
    dm = pd.to_datetime(df['delivery_month'])
    df['months_ahead'] = (dm.dt.year - df.date.dt.year) * 12 + dm.dt.month - df.date.dt.month
    df['ok'] = (df.basic_research_eligible.eq(True)
                & df[['open', 'high', 'low', 'close']].notna().all(axis=1)
                & (df.volume > 0) & (df.activation_dt <= df.date) & (df.expiry > df.date))
    return df


def select_repo(df, sym):
    """Exact copy of scripts/backtest_csc_zo.py contract selection."""
    v = df.ok & (df.expiry > df.date + pd.Timedelta(days=7)) & df.months_ahead.between(0, 6)
    el = df.loc[v].sort_values(['date', 'expiry', 'raw_symbol'])
    chosen, prev_sym, prev_exp = [], None, None
    for date, day in el.groupby('date', sort=True):
        held = day.loc[day.raw_symbol.eq(prev_sym)] if prev_sym else day.iloc[0:0]
        if len(held):
            sel = held.iloc[0]
        else:
            av = day if prev_exp is None else day.loc[day.expiry > prev_exp]
            if av.empty:
                continue
            sel = av.iloc[0]
        prev_sym, prev_exp = sel.raw_symbol, sel.expiry
        chosen.append(sel)
    r = pd.DataFrame(chosen).sort_values('date').reset_index(drop=True)
    r['stale'] = False
    return finish(r, df, sym)


def select_fixed(df, sym, roll_day=15):
    """Fixed-tenor policy.
    Cash-settled (CSC): always hold the 1-month-ahead contract (never the averaging month).
    Physical (ZO, CT): hold the nearest contract with >=2 months to delivery, or 1 month before
    day `roll_day` -> roll ~2 weeks before first notice. Calendar decides the contract (not
    today's volume); missing bars are carried forward and flagged stale."""
    dates = np.sort(df.loc[df.ok, 'date'].unique())
    ok = df.loc[df.ok]
    meta = (df.drop_duplicates('raw_symbol').set_index('raw_symbol')[['expiry', 'delivery_month']])
    meta['dm'] = pd.to_datetime(meta.delivery_month)
    rows, last = [], {}
    for d in dates:
        d = pd.Timestamp(d)
        ma = (meta.dm.dt.year - d.year) * 12 + meta.dm.dt.month - d.month
        if sym in CASH_SETTLED:
            cand = meta.loc[ma >= 1]
        else:
            cand = meta.loc[(ma >= 2) | ((ma == 1) & (d.day < roll_day))]
        cand = cand.loc[meta.loc[cand.index, 'expiry'] > d].sort_values('dm')
        if cand.empty:
            continue
        target = cand.index[0]
        bar = ok.loc[(ok.date == d) & (ok.raw_symbol == target)]
        if len(bar):
            s = bar.iloc[0].copy(); s['stale'] = False; last[target] = s
        elif target in last:
            s = last[target].copy(); s['date'] = d; s['stale'] = True
            s['open'] = s['close']; s['volume'] = 0
        else:
            continue  # contract never traded yet: skip day rather than invent a price
        rows.append(s)
    r = pd.DataFrame(rows).sort_values('date').reset_index(drop=True)
    return finish(r, df, sym)


def finish(r, raw, sym):
    sc = SCALE[sym]
    r['roll'] = r.raw_symbol.ne(r.raw_symbol.shift()); r.loc[0, 'roll'] = False
    for c in ('open', 'close'):
        r[f'{c}_usd'] = r[c] * sc
    r['mult'] = r.unit_of_measure_qty.astype(float)
    # same-day close of the previously held contract (for real roll execution)
    okr = raw.loc[raw.ok, ['date', 'raw_symbol', 'close']]
    prev = r.raw_symbol.shift()
    m = pd.DataFrame({'date': r.date, 'raw_symbol': prev}).merge(okr, on=['date', 'raw_symbol'], how='left')
    r['old_close_today_usd'] = np.where(r.roll, m['close'].to_numpy() * sc, np.nan)
    return r[['date', 'raw_symbol', 'open_usd', 'close_usd', 'mult', 'volume', 'roll', 'stale',
              'old_close_today_usd']]


def align(a, b, A, B):
    m = a.add_suffix(f'_{A}').rename(columns={f'date_{A}': 'date'}).merge(
        b.add_suffix(f'_{B}').rename(columns={f'date_{B}': 'date'}), on='date', how='inner')
    m = m.sort_values('date').reset_index(drop=True)
    for s in (A, B):
        m[f'change_{s}'] = m[f'raw_symbol_{s}'].ne(m[f'raw_symbol_{s}'].shift()); m.loc[0, f'change_{s}'] = False
        ln = np.log(m[f'close_usd_{s}'].to_numpy(float))
        inc = np.zeros(len(ln)); inc[1:] = np.diff(ln); inc[m[f'change_{s}'].to_numpy()] = 0.
        m[f'log_{s}'] = ln[0] + np.cumsum(inc)
    return m


# ---------------------------------------------------------------- stats
def estimate(pa, pb, signed_hedge=False):
    x = np.column_stack((pa, pb)); trace = cv95 = np.nan
    try:
        r = coint_johansen(x, 0, 1)
        cv = r.evec[:, 0]; beta = (-1.0 if signed_hedge else 1.0) * float(cv[1] / cv[0]); beta = beta if signed_hedge else abs(beta)
        trace, cv95 = float(r.lr1[0]), float(r.cvt[0][1])
        if not np.isfinite(beta) or beta <= 1e-8 or beta > 100:
            raise ValueError
        method = 'Johansen'
    except Exception:
        beta = float(np.cov(pa, pb)[0, 1] / np.var(pb, ddof=1)); beta = beta if signed_hedge else abs(beta); method = 'OLS fallback'
    sp = pa - beta * pb
    return beta, float(sp.mean()), float(sp.std(ddof=1)), method, trace, cv95


def half_life(s):
    y = np.diff(s); lag = s[:-1]
    if len(y) < 9 or np.var(lag) < 1e-15:
        return np.nan, False
    al = float(np.cov(y, lag)[0, 1] / np.var(lag, ddof=1))
    if not np.isfinite(al) or al >= 0:
        return np.nan, False
    return float(-np.log(2) / al), True


# ---------------------------------------------------------------- simulation
def simulate(df, A, B, cash0=100_000., johansen_filter=False, beta_gate=None,
             real_roll=False, block_stale=False, max_gross=2.0, signed_hedge=False,
             enforce_verified_rolls=False, tag=''):
    cfg = CFG; L = (A, B)
    n = len(df); is_n, oos = int(cfg['in_sample']), int(cfg['out_of_sample'])
    px = {s: df[f'close_usd_{s}'].to_numpy(float) for s in L}
    op = {s: df[f'open_usd_{s}'].to_numpy(float) for s in L}
    mu_ = {s: df[f'mult_{s}'].to_numpy(float) for s in L}
    oldc = {s: df[f'old_close_today_usd_{s}'].to_numpy(float) for s in L}
    stale = {s: df[f'stale_{s}'].to_numpy(bool) for s in L}
    vol = {s: df[f'volume_{s}'].to_numpy(float) for s in L}
    q = {s: 0 for s in L}; cash = cash0; prev_z = 0.
    beta = mu = sigma = None; tradable = True; prev_beta = None
    pending = None; direction = 0; entry_dt = entry_cash = None; cooling = 0
    fee_sum = 0.; roll_stale = roll_real = 0
    rec, ev, win = [], [], []
    sf, sl = float(cfg['fee']), float(cfg['slippage'])
    oa, ob = df[f'log_{A}'].to_numpy(float), df[f'log_{B}'].to_numpy(float)
    part = []
    for i in range(n):
        d = df.date.iloc[i]
        ch = {s: bool(df.loc[i, f'change_{s}']) for s in L}
        if i > 0:
            for s in L:
                if q[s] and ch[s]:
                    u = abs(q[s])
                    if real_roll and np.isfinite(oldc[s][i]):
                        # mark old contract to today's close, sell it, buy new at today's close
                        cash += q[s] * (oldc[s][i] - px[s][i - 1]) * mu_[s][i]
                        f = u * (sf + sl * oldc[s][i] * mu_[s][i]) + u * (sf + sl * px[s][i] * mu_[s][i])
                        cash -= f; fee_sum += f; roll_real += 1
                        ev.append(dict(date=str(d.date()), action='roll_real', leg=s, contracts=u, transaction_cost=f))
                        continue  # new contract carried from today's close; skip intraday step below
                    if enforce_verified_rolls:
                        raise RuntimeError(f'Unverified active-contract roll on {d.date()} {s}; cannot create executable PnL')
                    roll_stale += 1
                    f = u * (sf + sl * px[s][i - 1] * mu_[s][i - 1]) + u * (sf + sl * op[s][i] * mu_[s][i])
                    cash -= f; fee_sum += f
                    ev.append(dict(date=str(d.date()), action='roll_proxy', leg=s, contracts=u, transaction_cost=f))
                elif q[s]:
                    cash += q[s] * (op[s][i] - px[s][i - 1]) * mu_[s][i]
        can_trade = not (block_stale and (stale[A][i] or stale[B][i]))
        # Next roll date follows a fixed calendar-tenor rule, known before the session.
        # Do not initiate positions that would require an unobserved old-contract roll.
        next_roll = bool(i+1 < n and any(df.loc[i+1, f'change_{s}'] for s in L))
        if enforce_verified_rolls and next_roll and pending is not None and pending[0] == 'entry':
            pending = None
        if enforce_verified_rolls and any(ch.values()) and pending is not None and pending[0] == 'entry':
            pending = None
        if pending is not None and can_trade:
            action, sign, _ = pending
            if action == 'exit' and direction:
                g = 0.
                for s in L:
                    if q[s]:
                        c = abs(q[s]) * (sf + sl * op[s][i] * mu_[s][i]); cash -= c; fee_sum += c; g += c; q[s] = 0
                ev.append(dict(date=str(d.date()), action='exit', leg='pair', transaction_cost=g,
                               trade_pnl_usd=cash - entry_cash, hold_days=(d - entry_dt).days))
                direction = 0; entry_dt = entry_cash = None
            elif action == 'entry' and not direction and beta is not None and sigma > 1e-10:
                notion = cash * float(cfg['risk_pct']) / max((float(cfg['stop_loss_z']) - float(cfg['entry_z'])) * sigma, 1e-9)
                na, nb = notion, notion * abs(beta)
                if na + nb > max_gross * max(cash, 1):
                    k = max_gross * max(cash, 1) / (na + nb); na *= k; nb *= k
                qa = int(np.floor(na / max(op[A][i] * mu_[A][i], 1e-9)))
                qb = int(np.floor(nb / max(op[B][i] * mu_[B][i], 1e-9)))
                if min(qa, qb) >= 1:
                    q[A], q[B] = sign * qa, -sign * qb
                    c = sum(abs(q[s]) * (sf + sl * op[s][i] * mu_[s][i]) for s in L); cash -= c; fee_sum += c
                    direction = sign; entry_dt = d; entry_cash = cash + c
                    part.append({s: abs(q[s]) / max(vol[s][i], 1) for s in L})
                    ev.append(dict(date=str(d.date()), action='entry', leg='pair', contracts=f'{qa}/{qb}', transaction_cost=c,
                                   side='long spread' if sign > 0 else 'short spread'))
            pending = None
        for s in L:
            if q[s] and not (real_roll and ch[s] and i > 0 and np.isfinite(oldc[s][i])):
                cash += q[s] * (px[s][i] - op[s][i]) * mu_[s][i]
        z = np.nan
        if i + 1 >= is_n:
            if ((i + 1 - is_n) % oos == 0 and direction == 0) or beta is None:
                nb_, nmu, nsig, meth, tr, cv = estimate(oa[i - is_n + 1:i + 1], ob[i - is_n + 1:i + 1], signed_hedge=signed_hedge)
                passed = (tr > cv) if np.isfinite(tr) else False
                stable = True
                if beta_gate and prev_beta:
                    stable = (1 / beta_gate) <= nb_ / prev_beta <= beta_gate
                tradable = (passed or not johansen_filter) and stable and (nb_ > 0)
                beta, mu, sigma = nb_, nmu, nsig; prev_beta = nb_
                win.append(dict(date=str(d.date()), beta=beta, sigma=sigma, method=meth, trace=tr, cv95=cv,
                                positive_hedge=bool(nb_ > 0),
                                johansen_pass=bool(passed), tradable=bool(tradable)))
            if beta is not None and sigma > 1e-10:
                z = (oa[i] - beta * ob[i] - mu) / sigma
                w0 = max(0, i - int(cfg['rolling_window_days']) + 1)
                hl, mr = half_life(oa[w0:i + 1] - beta * ob[w0:i + 1])
                if direction:
                    hold = (d - entry_dt).days if entry_dt is not None else 0
                    if abs(z) > cfg['stop_loss_z'] or hold >= cfg['max_holding_period_days'] or direction * z >= -cfg['exit_z']:
                        if pending is None or pending[0] != 'exit':
                            pending = ('exit', 0, z)
                        if abs(z) > cfg['stop_loss_z']:
                            cooling = int(np.sign(z))
                elif cooling:
                    if z * cooling <= 0:
                        cooling = 0
                elif not pending and tradable and mr and np.isfinite(hl) and hl < cfg['max_halflife_days']:
                    if prev_z > cfg['entry_z'] and cfg['exit_z'] < z < cfg['entry_z']:
                        pending = ('entry', -1, z)
                    elif prev_z < -cfg['entry_z'] and -cfg['entry_z'] <= z < -cfg['exit_z']:
                        pending = ('entry', 1, z)
                prev_z = z
        # Pre-roll liquidation at this day's observed CLOSE of the *old* contracts.
        # Does not fabricate next-day old-contract prices. Fixed calendar tenor is assumed known.
        if enforce_verified_rolls and next_roll and direction:
            cost = sum(abs(q[s]) * (sf + sl * px[s][i] * mu_[s][i]) for s in L)
            cash -= cost; fee_sum += cost
            ev.append(dict(date=str(d.date()), action='exit', leg='pair', transaction_cost=cost,
                           trade_pnl_usd=cash-entry_cash, hold_days=(d-entry_dt).days,
                           side='pre_roll_liquidation'))
            q = {s: 0 for s in L}; direction = 0; entry_dt=entry_cash=None; pending=None
        rec.append(dict(date=d, equity=cash, z=z, qa=q[A], qb=q[B]))
    if direction:
        c = sum(abs(q[s]) * (sf + sl * px[s][-1] * mu_[s][-1]) for s in L); cash -= c; fee_sum += c
        ev.append(dict(date=str(df.date.iloc[-1].date()), action='exit', leg='pair', transaction_cost=c,
                       trade_pnl_usd=cash - entry_cash, hold_days=(df.date.iloc[-1] - entry_dt).days))
        rec[-1]['equity'] = cash
    eq = pd.DataFrame(rec)
    return eq, ev, win, summarize(eq, ev, win, fee_sum, roll_stale, roll_real, part, tag, A, B)


def summarize(eq, ev, win, fee, rs, rr, part, tag, A, B):
    e = eq.equity.to_numpy(float); dr = np.diff(e) / e[:-1]
    t = pd.DataFrame(ev); ex = t[t.action == 'exit'] if len(t) else t
    yrs = (eq.date.iloc[-1] - eq.date.iloc[0]).days / 365.25
    w = pd.DataFrame(win)
    return dict(
        run=tag, total_return=float(e[-1] / e[0] - 1), cagr=float((e[-1] / e[0]) ** (1 / yrs) - 1),
        sharpe=float(np.sqrt(252) * dr.mean() / dr.std(ddof=1)) if dr.std() > 0 else None,
        max_dd=float((e / np.maximum.accumulate(e) - 1).min()), trades=int(len(ex)),
        win_rate=float((ex.trade_pnl_usd > 0).mean()) if len(ex) else None,
        avg_hold_days=float(ex.hold_days.mean()) if len(ex) else None,
        costs_usd=float(fee), rolls_at_stale_close=int(rs), rolls_real_same_day=int(rr),
        windows=int(len(w)), johansen_pass=int(w.johansen_pass.sum()), windows_tradable=int(w.tradable.sum()),
        beta_min=float(w.beta.min()), beta_max=float(w.beta.max()),
        max_participation={s: float(max(p[s] for p in part)) if part else None for s in (A, B)},
        start=str(eq.date.iloc[0].date()), end=str(eq.date.iloc[-1].date()), days=int(len(eq)))
