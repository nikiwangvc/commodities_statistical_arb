"""Scorecard of the fixed backtest (27 November 2026): the evaluation metrics of the Trexquant study applied to
the pairs, a second data source, a no-lookahead test, an alpha regression and the 10-day window distribution.

1. Second source: CL/HO and HO/HO2 on the Bloomberg settlement series of the 6 November audit (true roll,
   January 2020 to February 2026), fixed rules, commission only (that file set has no per-contract volume).
2. Metrics per run: annual return and volatility, Sharpe ratio, Newey-West t of the mean daily return, maximum
   drawdown, share of days in a position, trades, hit rate, probabilistic and deflated Sharpe ratio.
3. No-lookahead test: the same run on data cut at a date must give the same equity path before that date.
4. Alpha: daily strategy return regressed on the daily returns of the two legs (HAC standard errors).
5. Ten-day windows: distribution of the strategy's return over every window of 10 trading days.

Usage: scorecard.py <repo_root> <ladder_outdir> <alex_energy_prices_dir> <trexquant_src> <outdir>
"""
import json, logging, os, shutil, sys, warnings
import numpy as np, pandas as pd
import statsmodels.api as sm
warnings.filterwarnings('ignore'); logging.basicConfig(level=logging.ERROR)
root, ladder, bbg, tq, out = sys.argv[1:6]
sys.path.insert(0, root); sys.path.insert(0, tq); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.makedirs(out, exist_ok=True); os.environ['MPLCONFIGDIR'] = out + '/mpl'; os.makedirs(out + '/mpl', exist_ok=True)
from src.engine.backtest.single_lag import run_single_lag
from tqalpha.metrics import nw_tstat, max_drawdown
from tqalpha.strategy import psr, dsr
from pairs import PAIRS, POINT_VALUE

FIXED = json.load(open(root + '/src/config/backtest_params_future_fixed.json'))
FIXED.update(risk_pct=0.05, make_chart=False)
N_TRIALS = 11           # pairs examined

def run(name, a, b, pdir, odir, params, mult):
    if os.path.exists(odir): shutil.rmtree(odir)
    res = run_single_lag(name, [a, b], [1.0, -1.0], mult, dict(params), pdir, odir,
                         initial_cash=10_000_000.0, integer_qty=True, log_price=False)
    return pd.read_csv(f'{odir}/timeseries.csv', dtype={'date': str}).assign(date=lambda t: t.date.str[:10]).set_index('date'), res

def _trades(d):
    f = f'{d}/trades.csv'
    return pd.read_csv(f) if os.path.exists(f) and os.path.getsize(f) > 5 else None

def metrics(ts, trades, label, source):
    eq = ts.equity.dropna(); r = eq.pct_change().dropna()
    n = len(r); yrs = n / 252
    in_pos = float((r != 0).mean())
    tr = trades if trades is not None else pd.DataFrame()
    wins = tr.pnl[tr.pnl > 0].sum() if len(tr) else 0.0; losses = -tr.pnl[tr.pnl < 0].sum() if len(tr) else 0.0
    sd = r.std(ddof=1)
    out = dict(run=label, source=source, first=eq.index[0], last=eq.index[-1], days=n,
               total_return=float(eq.iloc[-1] / eq.iloc[0] - 1), ann_return=float((eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1),
               ann_vol=float(sd * np.sqrt(252)), sharpe=float(r.mean() / sd * np.sqrt(252)) if sd > 0 else 0.0,
               nw_t=float(nw_tstat(r)) if sd > 0 else 0.0, max_drawdown=float((eq / eq.cummax() - 1).min()),
               days_in_position=in_pos, trades=int(len(tr)), hit_rate=float((tr.pnl > 0).mean()) if len(tr) else np.nan,
               profit_factor=float(wins / losses) if losses > 0 else np.nan,
               avg_hold_days=float(tr.holding_days.mean()) if len(tr) else np.nan)
    if sd > 0:
        out['psr_sharpe_above_0'] = float(psr(r)['psr']); d = dsr(r, N_TRIALS)
        out['dsr'] = float(d['dsr']); out['dsr_benchmark_sharpe'] = float(d['benchmark_ann'])
    return out, r

rows, series = [], {}
# ── Databento, final configuration (column 6 of the ladder) ─────────────────────────────────────────────────
for pair in PAIRS:
    d = f'{ladder}/runs/{pair}/6_johansen_gate'
    ts = pd.read_csv(f'{d}/timeseries.csv', dtype={'date': str}).assign(date=lambda t: t.date.str[:10]).set_index('date')
    tr = pd.read_csv(f'{d}/trades.csv') if os.path.exists(f'{d}/trades.csv') and os.path.getsize(f'{d}/trades.csv') > 5 else None
    m, r = metrics(ts, tr, pair, 'Databento 2023-2026, all fixes'); rows.append(m); series[('databento', pair)] = (ts, r)

# ── second source: Bloomberg settlements, true roll, 2020 to 2026 ────────────────────────────────────────────
second = dict(FIXED); second.pop('market_dir', None)
for k in ('cost_ticks', 'impact_y', 'max_participation', 'charge_rolls'): second[k] = 0
for pair, (a, b, fa, fb) in {'CL_HO': ('CL', 'HO', 'CL_true_roll', 'HO_true_roll'), 'HO_HO2': ('HO', 'HO2', 'HO_true_roll', 'HO2_true_roll')}.items():
    pdir = f'{out}/inputs_bloomberg/{pair}'; os.makedirs(pdir, exist_ok=True)
    for s, f in ((a, fa), (b, fb)):
        x = pd.read_csv(f'{bbg}/{f}.csv')[['date', 'close']]
        x.assign(open=x.close, high=x.close, low=x.close, volume=0)[['date', 'open', 'high', 'low', 'close', 'volume']].to_csv(f'{pdir}/{s}.csv', index=False)
    p = dict(second); p['fixed_beta'] = 1.0 if PAIRS[pair][2] else 0.0
    ts, res = run(pair, a, b, pdir, f'{out}/runs_bloomberg/{pair}', p, [POINT_VALUE[a], POINT_VALUE[b]])
    tr = _trades(f'{out}/runs_bloomberg/{pair}')
    m, r = metrics(ts, tr, pair, 'Bloomberg settlements 2020-2026, fixed rules, commission only'); rows.append(m); series[('bloomberg', pair)] = (ts, r)
    # the same rules as delivered, for the same window (lag present, gate off)
    base = json.load(open(root + '/src/config/backtest_params_future.json')); base.update(risk_pct=0.05, johansen_filter=False, make_chart=False)
    ts0, res0 = run(pair, a, b, pdir, f'{out}/runs_bloomberg/{pair}_as_delivered', base, [POINT_VALUE[a], POINT_VALUE[b]])
    m0, _ = metrics(ts0, _trades(f'{out}/runs_bloomberg/{pair}_as_delivered'), pair, 'Bloomberg settlements 2020-2026, as delivered')
    rows.append(m0); series[('bloomberg_as_delivered', pair)] = (ts0, None)
S = pd.DataFrame(rows); S.to_csv(f'{out}/scorecard.csv', index=False)
pd.set_option('display.width', 260, 'display.max_columns', 40)
print(S[['run', 'source', 'days', 'total_return', 'ann_return', 'ann_vol', 'sharpe', 'nw_t', 'max_drawdown', 'days_in_position', 'trades', 'hit_rate', 'psr_sharpe_above_0', 'dsr', 'dsr_benchmark_sharpe']].round(3).to_string(index=False))

# ── no-lookahead test: cut the data, the past must not change ────────────────────────────────────────────────
cut_rows = []
for pair, cut in (('CL_HO', '2025-02-14'), ('GC_GC2', '2025-02-14')):
    a, b, cal = PAIRS[pair]; src = f'{ladder}/inputs/{pair}'; pdir = f'{out}/inputs_cut/{pair}'; os.makedirs(pdir, exist_ok=True)
    for s in (a, b):
        x = pd.read_csv(f'{src}/{s}.csv', dtype={'date': str}); x[x.date <= cut].to_csv(f'{pdir}/{s}.csv', index=False)
        shutil.copy(f'{src}/{s}_market.csv', f'{pdir}/{s}_market.csv')
    p = dict(FIXED); p.update(market_dir=pdir, point_values=[POINT_VALUE[a], POINT_VALUE[b]], fixed_beta=1.0 if cal else 0.0, impact_on_spread=cal)
    ts_cut, _ = run(pair, a, b, pdir, f'{out}/runs_cut/{pair}', p, [POINT_VALUE[a], POINT_VALUE[b]])
    full = series[('databento', pair)][0]
    common = [d for d in ts_cut.index if d in full.index][:-2]          # the last dates carry the end-of-sample liquidation
    gap = (ts_cut.equity.loc[common] - full.equity.loc[common]).abs().max()
    zgap = (ts_cut.zscore.loc[common] - full.zscore.loc[common]).abs().max()
    cut_rows.append(dict(pair=pair, cut=cut, dates_compared=len(common), max_equity_gap_usd=float(gap), max_z_gap=float(zgap)))
C = pd.DataFrame(cut_rows); C.to_csv(f'{out}/no_lookahead_test.csv', index=False); print(C.to_string(index=False))

# ── alpha regression and ten-day windows ─────────────────────────────────────────────────────────────────────
alpha_rows, win_rows = [], []
for key in [('bloomberg', 'CL_HO'), ('databento', 'CL_HO'), ('bloomberg', 'HO_HO2'), ('databento', 'GC_GC2'), ('databento', 'RS_ZW')]:
    ts, r = series[key]
    ra, rb = ts.price_a.pct_change(), ts.price_b.pct_change()
    df = pd.DataFrame({'r': r, 'leg_a': ra, 'leg_b': rb}).dropna()
    if df.r.std() > 0:
        fit = sm.OLS(df.r, sm.add_constant(df[['leg_a', 'leg_b']])).fit(cov_type='HAC', cov_kwds={'maxlags': 5})
        alpha_rows.append(dict(source=key[0], pair=key[1], days=len(df), alpha_ann=float(fit.params['const'] * 252), alpha_t=float(fit.tvalues['const']),
                               beta_leg_a=float(fit.params['leg_a']), t_leg_a=float(fit.tvalues['leg_a']),
                               beta_leg_b=float(fit.params['leg_b']), t_leg_b=float(fit.tvalues['leg_b']), r2=float(fit.rsquared)))
    eq = ts.equity.dropna(); w = (eq.shift(-10) / eq - 1).dropna()
    last10 = float(eq.iloc[-1] / eq.iloc[-11] - 1)
    sr = float(r.mean() / r.std(ddof=1) * np.sqrt(252)) if r.std() > 0 else 0.0
    win_rows.append(dict(source=key[0], pair=key[1], windows=len(w), share_flat=float((w == 0).mean()), p2_5=float(w.quantile(0.025)),
                         p25=float(w.quantile(0.25)), median=float(w.median()), p75=float(w.quantile(0.75)), p97_5=float(w.quantile(0.975)),
                         worst=float(w.min()), best=float(w.max()), sharpe=sr, t_after_10_days=sr * np.sqrt(10 / 252),
                         years_for_t2=(2 / sr) ** 2 if sr > 0 else np.nan))
    w.rename('ret10').to_csv(f'{out}/windows10_{key[0]}_{key[1]}.csv'); eq.to_csv(f'{out}/equity_{key[0]}_{key[1]}.csv')
for key in [('bloomberg_as_delivered', 'CL_HO'), ('bloomberg_as_delivered', 'HO_HO2')]:
    series[key][0].equity.dropna().to_csv(f'{out}/equity_{key[0]}_{key[1]}.csv')
Aa = pd.DataFrame(alpha_rows); Aa.to_csv(f'{out}/alpha_regression.csv', index=False); print(Aa.round(4).to_string(index=False))
W = pd.DataFrame(win_rows); W.to_csv(f'{out}/ten_day_windows.csv', index=False); print(W.round(4).to_string(index=False))
