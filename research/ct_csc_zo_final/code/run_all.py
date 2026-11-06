"""Run both pair research audit scenarios, no NautilusTrader dependency."""
import json, sys, hashlib
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pair_bt as P

BASE = Path(__file__).resolve().parents[1]
DATA = Path(sys.argv[1]) if len(sys.argv)>1 else BASE/'inputs'
OUT = Path(sys.argv[2]) if len(sys.argv)>2 else BASE/'results'
OUT.mkdir(parents=True, exist_ok=True)
raw = {s: P.load_raw(DATA, s) for s in ('CSC', 'ZO', 'CT')}
sel_repo = {s: P.select_repo(raw[s], s) for s in raw}
sel_fix = {s: P.select_fixed(raw[s], s) for s in raw}
runs = []
for A, B in (('CSC', 'ZO'), ('CT', 'ZO')):
    dr = P.align(sel_repo[A], sel_repo[B], A, B)
    df = P.align(sel_fix[A], sel_fix[B], A, B)
    specs = [
        ('baseline_proxy', dr, {}),
        ('fixed_tenor_audited', df, dict(real_roll=True, block_stale=True,
               signed_hedge=True, enforce_verified_rolls=True)),
        ('fixed_tenor_johansen95', df, dict(real_roll=True, block_stale=True,
               johansen_filter=True, signed_hedge=True, enforce_verified_rolls=True)),
        ('fixed_tenor_johansen95_beta_gate', df, dict(real_roll=True, block_stale=True,
               johansen_filter=True, beta_gate=2., signed_hedge=True, enforce_verified_rolls=True)),
    ]
    for name, data, kw in specs:
        stem = f'{A}_{B}_{name}'
        try:
            eq, ev, win, result = P.simulate(data, A, B, tag=name, **kw)
            result.update(pair=f'{A}/{B}', status='completed', diagnostic_proxy=True)
            eq.to_csv(OUT/f'{stem}_equity.csv', index=False)
            pd.DataFrame(ev, columns=['date','action','leg','contracts','transaction_cost','trade_pnl_usd','hold_days','side']).to_csv(OUT/f'{stem}_events.csv', index=False)
            pd.DataFrame(win).to_csv(OUT/f'{stem}_windows.csv', index=False)
        except Exception as exc:
            result = dict(pair=f'{A}/{B}',run=name,status='BLOCKED',reason=str(exc),diagnostic_proxy=True)
        runs.append(result)
(OUT/'summary.json').write_text(json.dumps(runs, indent=2, allow_nan=False, default=str)+'\n')
metadata = dict(type='research_proxy_audit_not_Nour_native_engine',
  source='CT_CSC_ZO_FINAL_UPLOAD/research/ct_csc_zo_final/code/run_all.py',
  configuration=json.loads(P.CFG_PATH.read_text()),
  inputs={s:hashlib.sha256((DATA/f'{s}_dated.csv.gz').read_bytes()).hexdigest() for s in ('CSC','ZO','CT')},
  warning='Baseline results use research-proxy swap approximations. Corrected runs reject unverifiable active rolls. No result can be claimed as live executable fill or proprietary BlackBird replication.')
(OUT/'manifest.json').write_text(json.dumps(metadata,indent=2)+'\n')
cols=['pair','run','status','total_return','sharpe','max_dd','trades','rolls_at_stale_close','reason']
print(pd.DataFrame(runs).reindex(columns=cols).to_string(index=False))
print('Results:',OUT.resolve())
