"""Attribute the engine's P&L to contract-switch ("splice") days, measure leverage and the cost of the documented slippage.
Usage: attribution.py <outdir>"""
import sys, os, pickle, ast, pandas as pd, numpy as np
out = sys.argv[1]
pd.set_option('display.width', 260, 'display.max_columns', 40)
Rz = pickle.load(open(out + '/stitched.pkl', 'rb'))
MULT = {'CL': 1000.0, 'HO': 42000.0, 'HO2': 42000.0}
PAIRS = {'HO_HO2': ['HO', 'HO2'], 'CL_HO': ['CL', 'HO']}
def leg(variant, sym):
    root = sym.rstrip('2'); which = 'back' if sym.endswith('2') else 'front'
    return Rz[root][f'{variant}_{which}']
rows, trade_rows = [], []
for run in sorted(os.listdir(out + '/engine')):
    variant, win, pair = run.split('_', 2); a, b = PAIRS[pair]; d = f'{out}/engine/{run}'
    ts = pd.read_csv(d + '/timeseries.csv', parse_dates=['date']).set_index('date')
    eq = ts.equity; pnl = eq.diff().fillna(0.0)
    sw = pd.Series(False, index=ts.index)
    for s in (a, b):
        c = leg(variant, s).contract.reindex(ts.index)
        sw |= (c != c.shift()) & c.shift().notna()
    fills = pd.read_csv(d + '/nt_fills.csv')
    fills['sym'] = fills.instrument_id.str.split('.').str[0]
    fills['notional'] = fills.filled_qty * fills.avg_px * fills.sym.map(MULT)
    fills['fee'] = fills.commissions.apply(lambda x: sum(float(y.split()[0]) for y in ast.literal_eval(x)))
    fills['date'] = pd.to_datetime(fills.ts_last).dt.tz_localize(None).dt.normalize()
    tr = pd.read_csv(d + '/trades.csv') if os.path.exists(d + '/trades.csv') else pd.DataFrame()
    n_splice_trades = 0; lev = []
    for _, t in tr.iterrows():
        e, x = pd.Timestamp(t.entry_date), pd.Timestamp(t.exit_date)
        i0 = ts.index.get_loc(e); i1 = ts.index.get_loc(x)
        inside = bool(sw.iloc[i0 + 1:i1 + 1].any()); trigger = bool(sw.iloc[max(0, i0 - 2):i0 + 1].any())
        f = fills[fills.date == e]; gross = f.notional.sum() / eq.loc[e]; lev.append(gross)
        n_splice_trades += int(inside or trigger)
        trade_rows.append(dict(run=run, entry=t.entry_date, exit=t.exit_date, reason=t.action, days=int(t.holding_days), pnl_pct=round(100 * t.pnl_pct, 2),
                               switch_at_trigger=trigger, switch_while_held=inside, gross_notional_x_nav=round(gross, 2),
                               qty_a=int(f[f.sym == a].filled_qty.sum()), qty_b=int(f[f.sym == b].filled_qty.sum())))
    tot = eq.iloc[-1] - eq.iloc[0]
    doc_slip = 0.003 * fills.notional.sum()
    rows.append(dict(run=run, total_pnl_musd=tot / 1e6, pnl_on_switch_days_musd=pnl[sw].sum() / 1e6, pnl_other_days_musd=pnl[~sw].sum() / 1e6,
                     switch_days=int(sw.sum()), days=len(ts), trades=len(tr), trades_touching_switch=n_splice_trades,
                     median_gross_x_nav=np.median(lev) if lev else np.nan, max_gross_x_nav=max(lev) if lev else np.nan,
                     fees_charged_musd=fills.fee.sum() / 1e6, documented_slippage_musd=doc_slip / 1e6, pnl_after_doc_slippage_musd=(tot - doc_slip) / 1e6))
A = pd.DataFrame(rows); T = pd.DataFrame(trade_rows)
A.to_csv(out + '/attribution_summary.csv', index=False); T.to_csv(out + '/trades_all_runs.csv', index=False)
print(A.round(3).to_string(index=False)); print()
for run in ['repo_nour_HO_HO2', 'ok_nour_HO_HO2', 'repo_nour_CL_HO', 'ok_nour_CL_HO']:
    print('---', run); print(T[T.run == run].drop(columns='run').to_string(index=False))
