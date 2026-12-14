"""Checks on the CT/ZO and ZO/ZR runs: lag, fees, size against traded volume, hedge, stops, exits, cointegration.
Usage: analyze.py <data_branch_root> <fronts_dir> <outdir>"""
import sys, os, ast, json, warnings
import pandas as pd, numpy as np
warnings.filterwarnings('ignore')
root, fronts, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, root)
from src.stats.johansen_calc import run_johansen_test
pd.set_option('display.width', 280, 'display.max_columns', 60)
MULT = {'CT': 500.0, 'ZO': 50.0, 'ZR': 2000.0}
TICK_USD = {'CT': 0.01 * 500, 'ZO': 0.25 * 50, 'ZR': 0.005 * 2000}   # one minimum price move, in dollars per contract
PAIRS = {'CT_ZO': ('CT', 'ZO'), 'ZO_ZR': ('ZO', 'ZR')}
front = {s: pd.read_csv(f'{fronts}/{s}_front_mapping.csv', dtype={'date': str}).set_index('date') for s in MULT}
total = {s: pd.read_csv(f'{fronts}/{s}_total_volume.csv', dtype={'date': str}).set_index('date').total_volume for s in MULT}
runs, entries, stops, lag = [], [], [], []
for run in sorted(os.listdir(f'{out}/runs')):
    d = f'{out}/runs/{run}'; mode = run.split('_filter_')[0]; filt = run.split('_filter_')[1].split('_')[0]; pair = run[-5:]
    a, b = PAIRS[pair]
    ts = pd.read_csv(d + '/timeseries.csv', dtype={'date': str}).set_index('date'); eq = ts.equity
    tr = pd.read_csv(d + '/trades.csv'); f = pd.read_csv(d + '/nt_fills.csv')
    f['sym'] = f.instrument_id.str.split('.').str[0]; f['mult'] = f.sym.map(MULT)
    f['notional'] = f.filled_qty * f.avg_px * f.mult
    f['fee'] = f.commissions.apply(lambda x: sum(float(y.split()[0]) for y in ast.literal_eval(x)))
    f['stamp'] = pd.to_datetime(f.ts_last).dt.tz_localize(None).dt.normalize()
    # the date whose close was used for the fill
    if mode == 'team_timing':
        tf = pd.read_csv(d + '/timing_fills.csv')
        src = pd.to_datetime(tf.gc_source_ns, unit='ns').dt.strftime('%Y-%m-%d')
        f['px_date'] = src.values[:len(f)] if len(tf) == len(f) else (f.stamp - pd.Timedelta(days=1)).dt.strftime('%Y-%m-%d')
    else:
        f['px_date'] = f.stamp.dt.strftime('%Y-%m-%d')
    f['tick_cost'] = f.filled_qty * f.sym.map(TICK_USD)
    # lag checks (engine as delivered)
    if mode == 'as_delivered':
        staged = pd.read_csv(f'{out}/inputs/{mode}_{pair}/{b}.csv', dtype={'date': str}).set_index('date').close   # the file the engine read
        Bc = staged.reindex(ts.index); prev = staged.shift(1).reindex(ts.index)
        same = np.isclose(ts.price_b, Bc, atol=2e-6); late = np.isclose(ts.price_b, prev, atol=2e-6)
        ok = ~(same & late)[1:]   # leave out days when the close did not change
        fb = f[f.sym == b]
        lag.append(dict(run=run, days=int(ok.sum()), price_b_is_previous_close=float(late[1:][ok].mean()), price_b_is_same_day=float(same[1:][ok].mean()),
                        b_fills=len(fb), b_fills_at_previous_close=float(np.isclose(fb.avg_px, staged.shift(1).reindex(fb.px_date).values, atol=5e-4).mean()),
                        b_fills_at_same_close=float(np.isclose(fb.avg_px, staged.reindex(fb.px_date).values, atol=5e-4).mean())))
    # entries: first two fills of every trade
    first_dates = []
    for i in range(0, len(f) - 1, 4):
        fa, fb_ = f.iloc[i], f.iloc[i + 1]
        if fa.sym != a: fa, fb_ = fb_, fa
        nav_date = fa.stamp.strftime('%Y-%m-%d'); nav = eq.reindex([nav_date]).iloc[0] if nav_date in eq.index else eq[eq.index <= nav_date].iloc[-1]
        row = dict(run=run, mode=mode, filter=filt, pair=pair, px_date=fa.px_date, qty_a=int(fa.filled_qty), qty_b=int(fb_.filled_qty),
                   notional_a=fa.notional, notional_b=fb_.notional, hedge_b_over_a=fb_.notional / fa.notional, gross_x_nav=(fa.notional + fb_.notional) / nav)
        for leg, r_, s in [('a', fa, a), ('b', fb_, b)]:
            row[f'front_vol_{leg}'] = front[s].volume.get(r_.px_date, np.nan); row[f'total_vol_{leg}'] = total[s].get(r_.px_date, np.nan)
            row[f'share_front_{leg}'] = r_.filled_qty / row[f'front_vol_{leg}']; row[f'share_total_{leg}'] = r_.filled_qty / row[f'total_vol_{leg}']
        entries.append(row)
    for _, t in tr[tr.action == 'stop_loss'].iterrows():
        stops.append(dict(run=run, entry=t.entry_date, exit=t.exit_date, days=t.holding_days, loss_pct_nav=round(100 * t.pnl_pct, 2)))
    m = pd.read_csv(d + '/metrics.csv').iloc[0]; tot = eq.iloc[-1] - eq.iloc[0]
    ex = tr.action.value_counts().to_dict() if len(tr) else {}
    runs.append(dict(run=run, mode=mode, johansen_filter=filt, pair=pair, total_ret_pct=100 * tot / eq.iloc[0], sharpe=m.sharpe, max_dd_pct=100 * m.max_drawdown,
                     trades=len(tr), winners=int((tr.pnl > 0).sum()) if len(tr) else 0, avg_hold_d=tr.holding_days.mean() if len(tr) else np.nan,
                     exit_signal=ex.get('exit', 0), exit_time_limit=ex.get('max_holding_period', 0), exit_stop=ex.get('stop_loss', 0),
                     best_trade_pct=100 * tr.pnl_pct.max() if len(tr) else np.nan, worst_trade_pct=100 * tr.pnl_pct.min() if len(tr) else np.nan,
                     fees_usd=f.fee.sum(), fee_per_contract=f.fee.sum() / f.filled_qty.sum() if len(f) else np.nan,
                     one_tick_cost_usd=f.tick_cost.sum(), one_tick_cost_pct=100 * f.tick_cost.sum() / eq.iloc[0], doc_slippage_pct=100 * 0.003 * f.notional.sum() / eq.iloc[0]))
R = pd.DataFrame(runs); R.to_csv(out + '/results_summary.csv', index=False); print(R.round(3).to_string(index=False)); print()
L = pd.DataFrame(lag); L.to_csv(out + '/lag_check.csv', index=False); print(L.round(3).to_string(index=False)); print()
E = pd.DataFrame(entries); E.to_csv(out + '/entries_size_vs_volume.csv', index=False)
print(E.drop(columns=['mode', 'filter', 'pair']).round(3).to_string(index=False)); print()
St = pd.DataFrame(stops); St.to_csv(out + '/stop_loss_trades.csv', index=False); print(St.to_string(index=False)); print()
# cointegration test and hedge ratio at each re-estimation (repository function, 200 paired observations, every 50)
rows = []
for pair, (a, b) in PAIRS.items():
    A = pd.read_csv(f'{out}/inputs/team_timing_{pair}/{a}.csv', dtype={'date': str}).set_index('date').close
    B = pd.read_csv(f'{out}/inputs/team_timing_{pair}/{b}.csv', dtype={'date': str}).set_index('date').close
    df = pd.DataFrame({'A': A, 'B': B}).dropna()
    for n in range(200, len(df) + 1, 50):
        w = df.iloc[n - 200:n]; r = run_johansen_test(w, log_prices=True, cv_level=95); cv = r['coint_vector']; raw = -cv[1] / cv[0]
        rows.append(dict(pair=pair, window_start=w.index[0], window_end=w.index[-1], beta_raw=raw, beta_used=abs(raw), trace=r['trace_stat'], cv95=r['cv_95'],
                         cointegrated_95=bool(r['is_cointegrated']), corr_daily_returns=float(np.log(w).diff().corr().iloc[0, 1])))
Bt = pd.DataFrame(rows); Bt.to_csv(out + '/beta_by_window.csv', index=False); print(Bt.round(3).to_string(index=False))
print(Bt.groupby('pair').agg(windows=('beta_used', 'size'), passes=('cointegrated_95', 'sum'), beta_min=('beta_used', 'min'), beta_max=('beta_used', 'max'), negative=('beta_raw', lambda x: int((x < 0).sum())), corr=('corr_daily_returns', 'mean')).round(3))
corr = []
for pair, (a, b) in PAIRS.items():
    A = front[a].close; B = front[b].close; idx = A.index.intersection(B.index); idx = idx[idx >= '2023-11-20']
    ra = np.log(A.reindex(idx)).diff(); rb = np.log(B.reindex(idx)).diff()
    corr.append(dict(pair=pair, first_date=idx[0], last_date=idx[-1], paired_days=len(idx), daily_log_return_correlation=ra.corr(rb)))
C = pd.DataFrame(corr); C.to_csv(out + '/pair_correlation.csv', index=False); print(C.round(3).to_string(index=False))
