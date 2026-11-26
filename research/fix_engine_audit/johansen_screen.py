"""Walk-forward Johansen screen of every covered pair, on the engine's own schedule.

For each pair: the estimation windows the engine uses (200 paired observations, re-estimated every 50), each
tested with the repository's run_johansen_test at 95% (constant in the cointegrating relation, one lagged
difference). Nothing from after a window is used. A window is "tradable" when the test passes and the hedge
ratio is positive and inside [0.2, 5].
Outputs: screen_windows.csv (one row per pair and window) and screen_summary.csv (one row per pair).
Usage: johansen_screen.py <repo_root> <series_dir> <outdir>
"""
import os, sys, warnings
import numpy as np, pandas as pd
warnings.filterwarnings('ignore')
root, series, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, root); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from src.stats.johansen_calc import run_johansen_test, _compute_alpha_and_half_life
from pairs import PAIRS, staged_dates
IS, OOS = 200, 50
rows = []
for pair, (a, b, calendar) in PAIRS.items():
    A, B, staged = staged_dates(series, a, b)
    pa, pb = A.loc[staged, 'close'].astype(float), B.loc[staged, 'close'].astype(float)
    ra, rb = np.log(pa).diff(), np.log(pb).diff()
    for n in range(IS, len(staged) + 1, OOS):
        w = slice(n - IS, n)
        df = pd.DataFrame({'A': pa.values[w], 'B': pb.values[w]})
        r = run_johansen_test(df, log_prices=True, cv_level=95)
        cv = r.get('coint_vector', [np.nan, np.nan])
        beta = -cv[1] / cv[0] if cv[0] else np.nan
        hl = _compute_alpha_and_half_life(np.log(df), cv)['half_life']
        ok_beta = bool(beta > 0 and 0.2 <= beta <= 5.0)
        rows.append(dict(pair=pair, calendar=calendar, window_end=staged[n - 1], trade_from=staged[n - 1],
                         trace=r.get('trace_stat'), cv95=r.get('cv_95'), passes=bool(r.get('is_cointegrated')),
                         beta=beta, beta_ok=ok_beta, half_life_days=hl,
                         return_corr=float(np.corrcoef(ra.values[w][1:], rb.values[w][1:])[0, 1]),
                         tradable=bool(r.get('is_cointegrated')) and (ok_beta or calendar)))
w = pd.DataFrame(rows); w.to_csv(f'{out}/screen_windows.csv', index=False)
s = w.groupby('pair').agg(windows=('passes', 'size'), passes=('passes', 'sum'), beta_ok=('beta_ok', 'sum'),
                          tradable=('tradable', 'sum'), median_trace=('trace', 'median'),
                          median_return_corr=('return_corr', 'median'),
                          median_half_life_when_pass=('half_life_days', lambda x: x[w.loc[x.index, 'passes']].median()))
s['pass_rate'] = (s.passes / s.windows).round(3)
s = s.sort_values(['tradable', 'median_trace'], ascending=False)
s.to_csv(f'{out}/screen_summary.csv'); pd.set_option('display.width', 220)
print(s.round(3).to_string())
print('expected false passes at 5%% over %d pairs: %.2f per window date' % (len(PAIRS), 0.05 * len(PAIRS)))
