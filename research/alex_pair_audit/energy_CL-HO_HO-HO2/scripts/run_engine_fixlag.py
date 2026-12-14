"""Same repository engine, but leg B's bars are stamped one trading day earlier so that the engine
pairs A(t) with B(t) (this neutralises the one-bar lag on leg B without editing repository code).
Usage: run_engine_fixlag.py <repo_root> <stitched.pkl> <outdir>"""
import sys, os, json, pickle, logging, warnings
import pandas as pd, numpy as np
warnings.filterwarnings('ignore')
repo, pk, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, repo); logging.basicConfig(level=logging.ERROR)
from src.engine.backtest.single_lag import run_single_lag
Rz = pickle.load(open(pk, 'rb'))
params0 = json.load(open(repo + '/src/config/backtest_params_future.json'))
MULT = {'CL': 1000.0, 'HO': 42000.0, 'HO2': 42000.0}
PAIRS = {'HO_HO2': ['HO', 'HO2'], 'CL_HO': ['CL', 'HO']}
WINDOWS = {'nour': '2023-11-20', 'full': '2020-06-01'}
def series(variant, sym):
    root = sym.rstrip('2'); which = 'back' if sym.endswith('2') else 'front'
    return Rz[root][f'{variant}_{which}']
rows = []
for variant in ['repo', 'ok']:
    for win, start in WINDOWS.items():
        for pair, (a, b) in PAIRS.items():
            sa = series(variant, a); sb = series(variant, b)
            idx = sa.index.intersection(sb.index); idx = idx[idx >= start]
            pa = sa.close.reindex(idx); pb = sb.close.reindex(idx)
            pdir = f'{out}/prices_fix_{variant}_{win}_{pair}'; os.makedirs(pdir, exist_ok=True)
            # A: dates as they are.  B: value of day t stamped with the previous trading date.
            pd.DataFrame({'date': idx.strftime('%Y-%m-%d'), 'open': pa.values, 'high': pa.values, 'low': pa.values, 'close': pa.values, 'volume': 0}).to_csv(f'{pdir}/{a}.csv', index=False)
            bd = idx[:-1]; bv = pb.values[1:]
            first = pd.DataFrame({'date': [(idx[0] - pd.Timedelta(days=3)).strftime('%Y-%m-%d')], 'close': [pb.values[0]]})
            B = pd.concat([first, pd.DataFrame({'date': bd.strftime('%Y-%m-%d'), 'close': bv})])
            for c in ['open', 'high', 'low']: B[c] = B.close
            B['volume'] = 0; B[['date', 'open', 'high', 'low', 'close', 'volume']].to_csv(f'{pdir}/{b}.csv', index=False)
            params = dict(params0); params['risk_pct'] = 0.05
            odir = f'{out}/engine_fixlag/{variant}_{win}_{pair}'
            res = run_single_lag(pair, [a, b], [1.0, -1.0], [MULT[a], MULT[b]], params, pdir, odir, initial_cash=10_000_000.0, integer_qty=True, log_price=False)
            if not res: rows.append(dict(variant=variant, window=win, pair=pair, note='no result')); continue
            m = res['metrics']
            ts = pd.read_csv(f'{odir}/timeseries.csv', parse_dates=['date']).set_index('date')
            chk = float(np.isclose(ts.price_b.reindex(idx).dropna(), pb.reindex(ts.index).dropna().reindex(ts.price_b.reindex(idx).dropna().index)).mean())
            rows.append(dict(variant=variant, window=win, pair=pair, start=m.get('start'), end=m.get('end'), total_ret=m.get('total_return'), cagr=m.get('cagr'),
                             sharpe=m.get('sharpe'), max_dd=m.get('max_drawdown'), n_trades=m.get('n_trades', 0), win_rate=m.get('win_rate'), avg_hold=m.get('avg_holding_days'), b_same_day=chk))
            pickle.dump(dict(signals=res['signals'], trades=res['trades_df'], equity=res['equity']), open(f'{odir}/result.pkl', 'wb'))
df = pd.DataFrame(rows); pd.set_option('display.width', 250, 'display.max_columns', 30)
df.to_csv(f'{out}/engine_fixlag_summary.csv', index=False); print(df.round(4).to_string(index=False))
