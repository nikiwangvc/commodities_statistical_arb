"""Rerun every covered pair through the repository engine, turning the audit fixes on one at a time.

Step 0  as delivered            unchanged engine (leg B one bar late), $2 per contract, Johansen gate off
Step 1  + timing                both legs on the same date, orders filled at the next paired close
Step 2  + costs                 one tick per contract on every fill, round trip paid when a held contract rolls
Step 3  + volume cap, impact    orders capped at 10% of 20-day average volume; square-root impact (Y = 1)
Step 4  + sizing                size on the real distance to the stop; gross exposure capped at 4 times the account
Step 5  + hedge ratio           negative or out-of-bounds estimate rejects the window; calendar spreads one for one
Step 6  + Johansen gate         no entry in a window whose estimation sample fails the trace test at 95%
Step 6b sensitivity             step 6 with orders filled at the signal close instead of the next paired close

All steps: 200-day estimation, 50-day trading window, entry 2, exit 0.5, stop 4, 40-day limit, 5% at risk,
$10,000,000, team protocol window (199 paired observations of warm-up, then 20 November 2023 to 10 April 2026).
The values 1 tick, 10%, Y = 1 and 4 times are starting values to agree with the team, not calibrated.

Usage: run_ladder.py <repo_root> <series_dir> <outdir> [PAIR ...]
"""
import json, logging, os, shutil, sys, warnings
import pandas as pd
warnings.filterwarnings('ignore'); logging.basicConfig(level=logging.ERROR)
root, series, out = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, root); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ['MPLCONFIGDIR'] = out + '/mpl'; os.makedirs(out + '/mpl', exist_ok=True)
from src.engine.backtest.single_lag import run_single_lag
from pairs import PAIRS, POINT_VALUE, staged_dates, REPORT

base = json.load(open(root + '/src/config/backtest_params_future.json'))
base.update(risk_pct=0.05, johansen_filter=False, make_chart=False)
STEPS = [
    ('0_as_delivered', {}),
    ('1_timing', dict(sync_legs=True, fill_lag_bars=1)),
    ('2_costs', dict(cost_ticks=1.0, charge_rolls=True, use_market=True)),
    ('3_volume_cap_impact', dict(max_participation=0.10, impact_y=1.0)),
    ('4_sizing', dict(size_on_entry_z=True, max_gross_leverage=4.0)),
    ('5_hedge_ratio', dict(beta_policy='strict', beta_min=0.2, beta_max=5.0, calendar_beta=True)),
    ('6_johansen_gate', dict(johansen_filter=True)),
    # Sensitivity, not a fix: the final configuration with orders filled at the signal close.
    ('6b_fill_same_close', dict(fill_lag_bars=0)),
]
COLS = ['date', 'open', 'high', 'low', 'close', 'volume']
wanted = sys.argv[4:] or list(PAIRS)
rows = []
for pair in wanted:
    a, b, calendar = PAIRS[pair]
    A, B, staged = staged_dates(series, a, b)
    pdir = f'{out}/inputs/{pair}'; os.makedirs(pdir, exist_ok=True)
    A.loc[staged].reset_index()[COLS].to_csv(f'{pdir}/{a}.csv', index=False)
    B.loc[staged].reset_index()[COLS].to_csv(f'{pdir}/{b}.csv', index=False)
    for s in (a, b):
        shutil.copy(f'{series}/{s}_market.csv', f'{pdir}/{s}_market.csv')
    params = dict(base)
    for step, change in STEPS:
        change = dict(change)
        if change.pop('use_market', False):
            params['market_dir'] = pdir; params['point_values'] = [POINT_VALUE[a], POINT_VALUE[b]]
        if change.pop('calendar_beta', False) and calendar:
            params['fixed_beta'] = 1.0
        if 'impact_y' in change and calendar:
            params['impact_on_spread'] = True      # both legs trade as one spread order
        params.update(change)
        odir = f'{out}/runs/{pair}/{step}'
        if os.path.exists(odir): shutil.rmtree(odir)
        try:
            res = run_single_lag(pair, [a, b], [1.0, -1.0], [POINT_VALUE[a], POINT_VALUE[b]], dict(params), pdir, odir,
                                 initial_cash=10_000_000.0, integer_qty=True, log_price=False)
        except Exception as ex:
            rows.append(dict(pair=pair, step=step, note=repr(ex)[:200])); print('FAILED', pair, step, repr(ex)[:300], flush=True); continue
        if not res:
            rows.append(dict(pair=pair, step=step, note='no result')); continue
        m = res['metrics']
        json.dump(res['signals'], open(f'{odir}/signals.json', 'w'), default=str, indent=1)
        row = dict(pair=pair, step=step, total_return=m.get('total_return'), sharpe=m.get('sharpe'),
                   max_drawdown=m.get('max_drawdown'), trades=m.get('n_trades', 0), win_rate=m.get('win_rate'),
                   avg_hold_days=m.get('avg_holding_days'))
        fills = pd.read_csv(f'{odir}/nt_fills.csv') if os.path.exists(f'{odir}/nt_fills.csv') else pd.DataFrame()
        cb = f'{odir}/cost_breakdown.csv'
        if os.path.exists(cb) and os.path.getsize(cb) > 5:
            c = pd.read_csv(cb)
            row.update(commission=c.commission.sum(), spread_cost=c.spread.sum(), impact_cost=c.impact.sum(),
                       max_participation=c.participation.max())
        caps = f'{odir}/liquidity_caps.csv'
        if os.path.exists(caps) and os.path.getsize(caps) > 5:
            row['entries_capped'] = len(pd.read_csv(caps))
        rl = f'{odir}/rolls.csv'
        if os.path.exists(rl) and os.path.getsize(rl) > 5:
            row['rolls_paid'] = len(pd.read_csv(rl))
        row['report_return'], row['report_trades'] = REPORT.get(pair, (None, None))
        rows.append(row); print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items()}, flush=True)
df = pd.DataFrame(rows)
df.to_csv(f'{out}/ladder_summary.csv', index=False)
