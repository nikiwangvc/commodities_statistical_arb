"""Summary tables for the energy pair runs. Usage: summarize_energy.py <outdir>"""
import sys, os, json
import pandas as pd, numpy as np
out = sys.argv[1]
pd.set_option('display.width', 250, 'display.max_columns', 40)
R = []
for win in ['report', 'full']:
    f = f'{out}/{win}/engine_summary.csv'
    if not os.path.exists(f): continue
    d = pd.read_csv(f); d['window'] = win; R.append(d)
R = pd.concat(R)
EV0 = {'report': '2023-11-20', 'full': '2020-10-20'}
R['days'] = (pd.to_datetime(R.end) - pd.to_datetime(R.window.map(EV0))).dt.days * 252 / 365   # evaluation window, warm-up excluded
R['entries_per_10d'] = R.n_trades / R.days * 10
R['total_ret_pct'] = R.total_ret * 100
R.to_csv(f'{out}/energy_summary_all.csv', index=False)
for win in ['report', 'full']:
    d = R[R.window == win]
    if d.empty: continue
    print(f'\n===== window {win}: {d.start.min()} to {d.end.max()}')
    for mode in ['legs_aligned', 'team_timing', 'as_delivered']:
        x = d[d["mode"] == mode].pivot(index='pair', columns='johansen_filter', values=['total_ret_pct', 'n_trades', 'sharpe'])
        print(f'-- {mode}'); print(x.round(2).to_string())
    g = d[d['mode'] == 'team_timing'].groupby('johansen_filter').agg(trades=('n_trades', 'sum'), entries_per_10d=('entries_per_10d', 'sum'))
    print('team timing, all four pairs together:'); print(g.round(2).to_string())
# trade list of the gate-on, next-close runs
for win in ['report', 'full']:
    for pair in ['CL_HO', 'HO_XB', 'CL_XB', 'CL_CO']:
        p = f'{out}/{win}/runs/team_timing_filter_on_{pair}/trades.csv'
        if os.path.exists(p):
            t = pd.read_csv(p)
            if len(t): print(f'\n{win} {pair} gate on, next close:'); print(t[[c for c in t.columns if c in ('entry_date', 'exit_date', 'direction', 'pnl', 'pnl_pct', 'holding_days', 'exit_reason', 'reason')]].round(4).to_string(index=False))
