#!/usr/bin/env python3
"""Optional original-repository NautilusTrader diagnostics for CSC/ZO and CT/ZO.
Run from repository root: python scripts/run_ct_csc_zo_native_engine.py
This does not model dated individual contracts. Outputs must NOT be used as
verified futures P&L. Does not touch src or other users' research files.
"""
import hashlib
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'research/ct_csc_zo_final'
sys.path.insert(0,str(BASE/'code'))
import pair_bt as P

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def main():
    # Imported lazily so audit script still runs without NautilusTrader
    sys.path.insert(0,str(ROOT))
    from src.engine.backtest.single_lag import run_single_lag
    cfg=json.loads((ROOT/'src/config/backtest_params_future.json').read_text())
    raw={s:P.load_raw(BASE/'inputs',s) for s in ('CSC','CT','ZO')}
    chosen={s:P.select_repo(raw[s],s) for s in raw}
    out=BASE/'native_engine_diagnostics';out.mkdir(parents=True,exist_ok=True)
    all_results=[]
    for A,B in [('CSC','ZO'),('CT','ZO')]:
        pair=f'{A}_{B}'; work=out/pair; inputs=work/'inputs'; inputs.mkdir(parents=True,exist_ok=True)
        common=pd.Index(chosen[A].date).intersection(chosen[B].date)
        for s in (A,B):
            df=chosen[s].set_index('date').loc[common]
            sc=P.SCALE[s]
            p=pd.DataFrame({'Date':common,'Open':df.open_usd.to_numpy(),
               'Close':df.close_usd.to_numpy()})
            # Original data's high/low identified by date + raw_symbol.
            raw_s=raw[s].drop_duplicates(['date','raw_symbol'],keep='last')
            lookup=raw_s.set_index(['date','raw_symbol'])
            rows=[]
            for d,rs in zip(common,df.raw_symbol):
                row=lookup.loc[(d,rs)]
                rows.append((float(row.high)*sc,float(row.low)*sc,float(row.volume)))
            a=np.asarray(rows)
            p['High']=np.maximum.reduce([p.Open.to_numpy(),p.Close.to_numpy(),a[:,0]])
            p['Low']=np.minimum.reduce([p.Open.to_numpy(),p.Close.to_numpy(),a[:,1]])
            p['Volume']=a[:,2]
            p.to_csv(inputs/f'{s}.csv',index=False)
        mult=[float(chosen[s]['mult'].iloc[0]) for s in (A,B)]
        manifest={'pair':pair,'params':cfg,'raw_input_hashes':{s:sha(BASE/'inputs'/f'{s}_dated.csv.gz') for s in (A,B)},
                  'aligned_days':len(common),'source':'unmodified run_single_lag',
                  'IMPORTANT':'Synthetic per-symbol instrument, not dated contracts: rolls may generate impossible PnL.'}
        (work/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        try:
            res=run_single_lag(lag_name=f'{pair}_ORIGINAL_ENGINE_DIAGNOSTIC',
                assets=[A,B],coint_vec=[1.,-1.],multipliers=mult,params=cfg,
                prices_dir=str(inputs),output_dir=str(work/'native'),
                initial_cash=1_000_000.,integer_qty=True,log_price=False)
            equity=res.get('equity') if res else None
            if equity is None or equity.empty:raise RuntimeError('No equity series returned')
            m={'pair':pair,'status':'completed_synthetic_only','bars':len(equity),
               'total_return_synthetic':float(equity.iloc[-1]/1_000_000.-1),
               'metrics':res.get('metrics',{}),
               'caution':'Synthetic contract ID ignores roll, NOT executable or comparable to dated-contract PnL.'}
        except Exception as ex:
            m={'pair':pair,'status':'failed','reason':str(ex)}
        (work/'summary.json').write_text(json.dumps(m,indent=2,default=str)+'\n'); all_results.append(m)
        print(pair,m['status'],m.get('reason',''))
    (out/'summary.json').write_text(json.dumps(all_results,indent=2,default=str)+'\n')
if __name__=='__main__':main()
