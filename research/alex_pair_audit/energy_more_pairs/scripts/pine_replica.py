"""Python replica of the TradingView replay script p010_pair_replay_v8.pine, from its documented rules
(note of 27 November 2026): 200-bar estimation, re-estimated every 50 bars when flat; hedge ratio by regression of
log A on log B (1 for calendar pairs); Engle-Granger gate (Dickey-Fuller t-statistic on the residual below -3.34) and
half-life of at most 15 bars; entry when |z| comes back inside 2 (and above 0.5); exit when z crosses 0.5; stop at 4;
40-bar limit; orders filled at the next close; 5% of equity at risk between entry and stop; gross exposure capped at
4 times equity; $2 plus one tick per contract and fill; $10,000,000 account.
Usage: pine_replica.py <A.csv> <B.csv> <multA> <multB> <tickA> <tickB> <start> <end> [calendar]
The csv files need columns date and close. Prints the trades and the summary; writes nothing."""
import sys, numpy as np, pandas as pd

fa, fb, mA, mB, tA, tB, start, end = sys.argv[1:9]
mA, mB, tA, tB = float(mA), float(mB), float(tA), float(tB)
calendar = len(sys.argv) > 9 and sys.argv[9] == 'calendar'
EST, STEP, ENTRY, EXIT, STOP, MAXBARS, RISK, GROSSCAP, EQ0, DFCRIT, HLMAX = 200, 50, 2.0, 0.5, 4.0, 40, 0.05, 4.0, 10_000_000.0, -3.34, 15.0

A = pd.read_csv(fa, dtype={'date': str}).set_index('date').close
B = pd.read_csv(fb, dtype={'date': str}).set_index('date').close
idx = A.index.intersection(B.index).sort_values()
A, B = A.reindex(idx).astype(float), B.reindex(idx).astype(float)
la, lb = np.log(A.values), np.log(B.values)
dates = list(idx)
i0 = next(i for i, d in enumerate(dates) if d >= start)
assert i0 >= EST, 'not enough history before start'
i1 = max(i for i, d in enumerate(dates) if d <= end)

def estimate(i):
    """Estimate on bars i-EST .. i-1 (the bar i is the first bar of the trading window)."""
    ya, yb = la[i - EST:i], lb[i - EST:i]
    if calendar:
        beta = 1.0; alpha = float(np.mean(ya - yb))
    else:
        beta, alpha = np.polyfit(yb, ya, 1)
    e = ya - alpha - beta * yb
    mu, sd = float(e.mean()), float(e.std(ddof=1))
    de = np.diff(e); x = e[:-1]
    X = np.column_stack([np.ones_like(x), x])
    coef, res, *_ = np.linalg.lstsq(X, de, rcond=None)
    resid = de - X @ coef; s2 = float(resid @ resid) / (len(de) - 2)
    se_b = np.sqrt(s2 * np.linalg.inv(X.T @ X)[1, 1])
    tstat = float(coef[1] / se_b)
    hl = float(-np.log(2) / np.log(1 + coef[1])) if -1 < coef[1] < 0 else float('inf')
    gate = tstat < DFCRIT and hl <= HLMAX
    return dict(alpha=alpha, beta=beta, mu=mu, sd=sd, tstat=tstat, hl=hl, gate=gate)

eq = EQ0; pos = None; trades = []; pending = None; est = None; last_est = None; windows = []
zprev = None; equity_curve = []
for i in range(i0, i1 + 1):
    # re-estimate every STEP bars when flat (or at the first flat bar after)
    if est is None or (i - last_est >= STEP and pos is None and pending is None):
        est = estimate(i); last_est = i; windows.append(dict(start=dates[i], **est))
    z = (la[i] - est['alpha'] - est['beta'] * lb[i] - est['mu']) / est['sd']
    # fills at this close for orders decided on the previous bar
    if pending is not None:
        kind = pending['kind']
        if kind == 'entry':
            side = pending['side']; zE = pending['z']
            N = RISK * eq / (est['sd'] * (STOP - abs(zE)))
            qa = int(N / (A.iloc[i] * mA)); qb = int(est['beta'] * N / (B.iloc[i] * mB))
            gross = qa * A.iloc[i] * mA + qb * B.iloc[i] * mB
            if gross > GROSSCAP * eq:
                f = GROSSCAP * eq / gross; qa, qb = int(qa * f), int(qb * f)
            cost = (qa + qb) * 2 + qa * tA + qb * tB
            eq -= cost
            pos = dict(side=side, qa=qa, qb=qb, pa=A.iloc[i], pb=B.iloc[i], entry=dates[i], bar=i, cost=cost, zE=zE, est=est)
        else:
            qa, qb, side = pos['qa'], pos['qb'], pos['side']
            pnl = side * (-(A.iloc[i] - pos['pa']) * qa * mA + (B.iloc[i] - pos['pb']) * qb * mB)   # side=+1: short A, long B
            cost = (qa + qb) * 2 + qa * tA + qb * tB
            eq += pnl - cost
            trades.append(dict(entry=pos['entry'], exit=dates[i], side='short spread' if side > 0 else 'long spread', qa=qa, qb=qb,
                               pnl=round(pnl - cost - pos['cost'], 0), pnl_pct=round((pnl - cost - pos['cost']) / EQ0 * 100, 2),
                               bars=i - pos['bar'], reason=pending['reason'], z_entry=round(pos['zE'], 2)))
            pos = None
        pending = None
    # decisions at this close, executed at the next close
    if pos is not None:
        side = pos['side']; zs = side * z   # positive when the trade is still "out"
        if zs <= EXIT: pending = dict(kind='exit', reason='signal')
        elif zs >= STOP: pending = dict(kind='exit', reason='stop')
        elif i - pos['bar'] >= MAXBARS: pending = dict(kind='exit', reason='time')
    elif zprev is not None and est['gate'] and abs(zprev) > ENTRY and EXIT < abs(z) <= ENTRY:
        pending = dict(kind='entry', side=1 if z > 0 else -1, z=z)
    zprev = z
    mtm = eq
    if pos is not None:
        mtm += pos['side'] * (-(A.iloc[i] - pos['pa']) * pos['qa'] * mA + (B.iloc[i] - pos['pb']) * pos['qb'] * mB)
    equity_curve.append(mtm)
ec = pd.Series(equity_curve, index=dates[i0:i1 + 1])
if pos is not None:
    print('open position at the end:', pos['entry'], 'mark to market', round(ec.iloc[-1] - eq, 0))
ret = ec.pct_change().dropna()
sharpe = float(ret.mean() / ret.std() * np.sqrt(252)) if ret.std() > 0 else 0.0
W = pd.DataFrame(windows)
print(f'{fa.split("/")[-1]} / {fb.split("/")[-1]}  {dates[i0]} to {dates[i1]}: total {ec.iloc[-1] / EQ0 - 1:+.2%}, {len(trades)} trades, Sharpe {sharpe:.2f}, '
      f'gate passed {int(W.gate.sum())} of {len(W)} windows, max |z| last 10 bars n/a')
print(W[['start', 'beta', 'tstat', 'hl', 'gate']].round(3).to_string(index=False))
if trades: print(pd.DataFrame(trades).to_string(index=False))
