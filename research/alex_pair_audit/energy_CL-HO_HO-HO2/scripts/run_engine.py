"""Run the repository's own NautilusTrader walk-forward engine on CL/HO and HO/HO2.
Usage: run_engine.py <repo_root> <stitched.pkl> <outdir>"""
import sys, os, json, pickle, logging, warnings
import pandas as pd, numpy as np
warnings.filterwarnings('ignore')
repo, pk, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, repo)
logging.basicConfig(level=logging.ERROR)
from src.engine.backtest.single_lag import run_single_lag
Rz = pickle.load(open(pk, 'rb'))
params0 = json.load(open(repo + '/src/config/backtest_params_future.json'))
MULT = {'CL': 1000.0, 'HO': 42000.0, 'HO2': 42000.0}
PAIRS = {'HO_HO2': ['HO', 'HO2'], 'CL_HO': ['CL', 'HO']}
WINDOWS = {'nour': '2023-11-20', 'full': '2020-06-01'}

def series(variant, sym):
    root = sym.rstrip('2'); which = 'back' if sym.endswith('2') else 'front'
    return Rz[root][f'{variant}_{which}']

def write_prices(variant, start, d):
    os.makedirs(d, exist_ok=True)
    for sym in ['CL', 'HO', 'HO2']:
        s = series(variant, sym); s = s[s.index >= start]
        pd.DataFrame({'date': s.index.strftime('%Y-%m-%d'), 'open': s.close.values, 'high': s.close.values,
                      'low': s.close.values, 'close': s.close.values, 'volume': 0}).to_csv(f'{d}/{sym}.csv', index=False)

rows = []
runs = [(v, w, p, r, jf) for v in ['repo', 'ok'] for w in WINDOWS for p in PAIRS for r, jf in [(0.05, False)]]
for variant, win, pair, risk, jf in runs:
    pdir = f'{out}/prices_{variant}_{win}'; write_prices(variant, WINDOWS[win], pdir)
    params = dict(params0); params['risk_pct'] = risk; params['johansen_filter'] = jf
    odir = f'{out}/engine/{variant}_{win}_{pair}'
    res = run_single_lag(pair, PAIRS[pair], [1.0, -1.0], [MULT[a] for a in PAIRS[pair]], params, pdir, odir,
                         initial_cash=10_000_000.0, integer_qty=True, log_price=False)
    if not res:
        rows.append(dict(variant=variant, window=win, pair=pair, note='no result')); continue
    m = res['metrics']; t = res['trades_df']
    fills = pd.read_csv(f'{odir}/nt_fills.csv') if os.path.exists(f'{odir}/nt_fills.csv') else pd.DataFrame()
    rows.append(dict(variant=variant, window=win, pair=pair, start=m.get('start'), end=m.get('end'), n_days=m.get('n_days'),
                     total_ret=m.get('total_return'), cagr=m.get('cagr'), sharpe=m.get('sharpe'), max_dd=m.get('max_drawdown'),
                     n_trades=m.get('n_trades', 0), win_rate=m.get('win_rate'), avg_hold=m.get('avg_holding_days'), n_fills=len(fills)))
    pickle.dump(dict(signals=res['signals'], trades=t, equity=res['equity']), open(f'{odir}/result.pkl', 'wb'))
df = pd.DataFrame(rows); pd.set_option('display.width', 250, 'display.max_columns', 30)
df.to_csv(f'{out}/engine_summary.csv', index=False); print(df.round(4).to_string(index=False))
