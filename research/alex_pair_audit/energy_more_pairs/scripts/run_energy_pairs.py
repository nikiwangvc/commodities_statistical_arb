"""Run the energy pairs CL/HO, HO/XB, CL/XB and CL/CO (true front-month series from the Bloomberg file) through the repository's NautilusTrader engine, in three timing modes:
  as_delivered : src.engine.backtest.single_lag.run_single_lag, unchanged (leg B is read one bar late);
  legs_aligned : same unchanged engine; leg B's close of day t is stamped with the previous paired date,
                 so the engine pairs A(t) with B(t) and fills both at the close of day t;
  team_timing  : the team's entry point research.gc_gc2_report_replication.single_lag.run_single_lag
                 (signal on a synchronised completed pair, orders filled at the next paired close).
Each mode is run with johansen_filter off (configuration on main) and on (team protocol). Risk 5%, $10,000,000.
Staging follows the team protocol: 199 paired observations before 2023-11-20, then 2023-11-20 to 2026-04-10.
Point values are the true US dollar values of one unit of the quoted price: CT 500, ZO 50, ZR 2000.
Usage: run_energy_pairs.py <data_branch_root> <fronts_dir> <outdir> <window: report|full>"""
import sys, os, json, logging, warnings, shutil
import pandas as pd, numpy as np
warnings.filterwarnings('ignore')
root, fronts, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, root); logging.basicConfig(level=logging.ERROR)
os.environ['MPLCONFIGDIR'] = out + '/mpl'; os.makedirs(out + '/mpl', exist_ok=True)
from src.engine.backtest.single_lag import run_single_lag as native_run
import research.gc_gc2_report_replication.single_lag as team
params0 = json.load(open(root + '/src/config/backtest_params_future.json'))
MULT = {'CL': 1000.0, 'HO': 42000.0, 'XB': 42000.0, 'CO': 1000.0}
PAIRS = {'CL_HO': ['CL', 'HO'], 'HO_XB': ['HO', 'XB'], 'CL_XB': ['CL', 'XB'], 'CL_CO': ['CL', 'CO']}
WINDOW = sys.argv[4] if len(sys.argv) > 4 else 'report'
EV0, EV1 = ('2023-11-20', '2026-02-13') if WINDOW == 'report' else ('2020-10-20', '2026-02-13')
COLS = ['date', 'open', 'high', 'low', 'close', 'volume']
rows = []
for pair, (a, b) in PAIRS.items():
    A = pd.read_csv(f'{fronts}/{a}.csv', dtype={'date': str}).set_index('date')
    B = pd.read_csv(f'{fronts}/{b}.csv', dtype={'date': str}).set_index('date')
    idx = A.index.intersection(B.index).sort_values()
    hist = [d for d in idx if d < EV0][-199:]; ev = [d for d in idx if EV0 <= d <= EV1]
    assert len(hist) == 199, (pair, len(hist))
    staged = hist + ev
    print(pair, 'paired dates', len(idx), 'warm-up', len(hist), hist[0], hist[-1], 'evaluation', len(ev), ev[0], ev[-1], flush=True)
    for mode in ['as_delivered', 'legs_aligned', 'team_timing']:
        pdir = f'{out}/inputs/{mode}_{pair}'; os.makedirs(pdir, exist_ok=True)
        A.loc[staged].reset_index()[COLS].to_csv(f'{pdir}/{a}.csv', index=False)
        Bs = B.loc[staged].reset_index()[COLS]
        if mode == 'legs_aligned':
            d = pd.to_datetime(Bs.date)
            Bs['date'] = [(d.iloc[0] - pd.Timedelta(days=1)).strftime('%Y-%m-%d')] + list(Bs.date.iloc[:-1])
        Bs.to_csv(f'{pdir}/{b}.csv', index=False)
        for filt in [False, True]:
            params = dict(params0); params['risk_pct'] = 0.05; params['johansen_filter'] = filt
            tag = f"{mode}_{'filter_on' if filt else 'filter_off'}_{pair}"
            odir = f'{out}/runs/{tag}'
            if os.path.exists(odir): shutil.rmtree(odir)
            fn = team.run_single_lag if mode == 'team_timing' else native_run
            try:
                res = fn(pair, [a, b], [1.0, -1.0], [MULT[a], MULT[b]], params, pdir, odir, initial_cash=10_000_000.0, integer_qty=True, log_price=False)
            except Exception as ex:
                print('FAILED', tag, repr(ex)[:300], flush=True); rows.append(dict(run=tag, note=repr(ex)[:200])); continue
            if not res: rows.append(dict(run=tag, note='no result')); continue
            m = res['metrics']
            json.dump(res['signals'], open(f'{odir}/signals.json', 'w'), default=str, indent=1)
            json.dump(m, open(f'{odir}/returned_metrics.json', 'w'), default=str, indent=1)
            rows.append(dict(run=tag, mode=mode, johansen_filter=filt, pair=pair, start=m.get('start'), end=m.get('end'), total_ret=m.get('total_return'),
                             sharpe=m.get('sharpe'), max_dd=m.get('max_drawdown'), n_trades=m.get('n_trades', 0), win_rate=m.get('win_rate'), avg_hold=m.get('avg_holding_days')))
            print(rows[-1], flush=True)
df = pd.DataFrame(rows); pd.set_option('display.width', 250, 'display.max_columns', 30)
df.to_csv(f'{out}/engine_summary.csv', index=False); print(df.round(4).to_string(index=False))
