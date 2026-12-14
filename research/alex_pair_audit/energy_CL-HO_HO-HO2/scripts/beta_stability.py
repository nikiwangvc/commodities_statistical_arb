"""Hedge ratio and cointegration test at every walk-forward re-estimation (200-day window, every 50 days),
using the repository's own run_johansen_test().  Usage: beta_stability.py <repo_root> <stitched.pkl> <outdir>"""
import sys, pickle, warnings, pandas as pd, numpy as np
warnings.filterwarnings('ignore')
repo, pk, out = sys.argv[1], sys.argv[2], sys.argv[3]; sys.path.insert(0, repo)
from src.stats.johansen_calc import run_johansen_test
Rz = pickle.load(open(pk, 'rb'))
def s(variant, sym):
    root = sym.rstrip('2'); which = 'back' if sym.endswith('2') else 'front'; return Rz[root][f'{variant}_{which}'].close
rows = []
for pair, (a, b) in {'HO_HO2': ('HO', 'HO2'), 'CL_HO': ('CL', 'HO')}.items():
    for variant in ['ok', 'repo']:
        df = pd.DataFrame({'A': s(variant, a), 'B': s(variant, b)}).dropna(); df = df[df.index >= '2020-06-01']
        for n in range(200, len(df) + 1, 50):
            w = df.iloc[n - 200:n]; r = run_johansen_test(w, log_prices=True, cv_level=95)
            cv = r['coint_vector']; raw = -cv[1] / cv[0]
            rows.append(dict(pair=pair, stitch=variant, window_end=w.index[-1].date(), beta_raw=raw, beta_used=abs(raw), trace=r['trace_stat'], cv95=r['cv_95'], cointegrated_95=bool(r['is_cointegrated'])))
B = pd.DataFrame(rows); B.to_csv(out + '/beta_by_window.csv', index=False)
pd.set_option('display.width', 220)
g = B.groupby(['pair', 'stitch']).agg(windows=('beta_used', 'size'), beta_min=('beta_used', 'min'), beta_p25=('beta_used', lambda x: x.quantile(.25)), beta_median=('beta_used', 'median'),
                                       beta_p75=('beta_used', lambda x: x.quantile(.75)), beta_max=('beta_used', 'max'), negative_raw_beta=('beta_raw', lambda x: int((x < 0).sum())),
                                       pass_johansen_95=('cointegrated_95', 'sum'))
g['outside_0.5_to_2'] = B.groupby(['pair', 'stitch']).beta_used.apply(lambda x: int(((x < 0.5) | (x > 2)).sum()))
print(g.round(3).to_string())
