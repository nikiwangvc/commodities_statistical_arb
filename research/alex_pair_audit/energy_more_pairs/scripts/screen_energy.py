"""Walk-forward cointegration screen for the energy pairs, on the engine's own schedule (200-day estimation,
every 50 paired days), with the repository's run_johansen_test at the 95% level. Nothing after a window is used.
Usage: screen_energy.py <data_branch_root> <fronts_dir> <outdir>"""
import sys, warnings
import pandas as pd, numpy as np
warnings.filterwarnings('ignore')
root, fronts, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, root)
from src.stats.johansen_calc import run_johansen_test
pd.set_option('display.width', 250, 'display.max_columns', 40)
PAIRS = {'CL_HO': ('CL', 'HO'), 'HO_XB': ('HO', 'XB'), 'CL_XB': ('CL', 'XB'), 'CL_CO': ('CL', 'CO')}
F = {s: pd.read_csv(f'{fronts}/{s}.csv', dtype={'date': str}).set_index('date').close for s in ['CL', 'HO', 'XB', 'CO']}

def half_life(s):
    ds = s.diff().dropna(); x = s.shift(1).dropna().loc[ds.index]
    b = np.polyfit(x, ds, 1)[0]
    return float(-np.log(2) / np.log(1 + b)) if -1 < b < 0 else float('inf')

rows = []
for pair, (a, b) in PAIRS.items():
    idx = F[a].index.intersection(F[b].index).sort_values()
    df = pd.DataFrame({a: F[a].reindex(idx), b: F[b].reindex(idx)})
    for n in range(200, len(df) + 1, 50):
        w = df.iloc[n - 200:n]
        r = run_johansen_test(w, log_prices=True, cv_level=95)
        cv = r['coint_vector']; beta = float(-cv[1] / cv[0])
        lw = np.log(w); spread = lw[a] - beta * lw[b]
        rows.append(dict(pair=pair, window_end=w.index[-1], trace=float(r.get('trace_stat', np.nan)) if isinstance(r, dict) else np.nan,
                         passes_95=bool(r['is_cointegrated']), beta=beta, usable=bool(r['is_cointegrated'] and 0.2 <= beta <= 5),
                         corr_daily_returns=float(lw.diff().corr().iloc[0, 1]), half_life_days=half_life(spread),
                         report_window=w.index[-1] >= '2023-11-20'))
W = pd.DataFrame(rows); W.to_csv(f'{out}/screen_windows.csv', index=False)
g = W.groupby('pair').agg(windows=('passes_95', 'size'), passes=('passes_95', 'sum'), usable=('usable', 'sum'), beta_min=('beta', 'min'), beta_max=('beta', 'max'),
                          median_corr=('corr_daily_returns', 'median'), median_half_life=('half_life_days', 'median'))
g2 = W[W.report_window].groupby('pair').agg(windows_report=('passes_95', 'size'), passes_report=('passes_95', 'sum'))
g = g.join(g2); g.to_csv(f'{out}/screen_summary.csv')
print(g.round(3).to_string())
print('first window end', W.window_end.min(), 'last', W.window_end.max())
