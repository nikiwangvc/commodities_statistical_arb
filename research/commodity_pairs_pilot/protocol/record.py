"""Record the two frozen signal rules for an explicit pair of dated contracts."""
import argparse, ast, json
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.linalg import eigh
R=Path(__file__).resolve().parents[1]
tree=ast.parse((R/'reference/audit.py').read_text())
exec(compile(ast.Module([n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='model'],[]),'audit','exec'))
parser=argparse.ArgumentParser()
for key in ['bars','leg-a','leg-b','date','out']:
    parser.add_argument('--'+key,required=True)
parser.add_argument('--start',default='2026-12-01')
args=parser.parse_args()
frame=pd.read_csv(args.bars,parse_dates=['date'])
prices=frame.pivot(index='date',columns='symbol',values='close')[[args.leg_a,args.leg_b]].sort_index()
date=pd.Timestamp(args.date); start=pd.Timestamp(args.start)
prices=prices.loc[:date].dropna()
if prices.empty or prices.index[-1]!=date or date<start: parser.error('Both completed closes on the requested date are required.')
t=len(prices)-1; first=prices.index.searchsorted(start); ref=first+50*((t-first)//50)
if ref<400: parser.error('Need 400 prior paired observations before the common fit date.')
out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
target=out/f'{args.date}_{args.leg_a}_{args.leg_b}.json'
row=dict(date=args.date,start=args.start,leg_a=args.leg_a,leg_b=args.leg_b,recorded_utc=datetime.now(timezone.utc).isoformat())
for label,n,lo,hi in [('primary',200,15.4943,3.8415),('shadow',400,13.4294,2.7055)]:
    history=prices.iloc[ref-n:ref];recent=prices.iloc[-20:]
    if (history<=0).any().any() or (recent<=0).any().any(): parser.error('Nonpositive price in log window.')
    beta,a,b,sd,j0,j1=model(np.log(history.to_numpy()))
    def spread(p): return np.log(p.iloc[:,0])-beta*np.log(p.iloc[:,1])
    w=spread(recent).to_numpy();z=(w-spread(history).mean())/sd
    alpha=np.linalg.lstsq(np.column_stack([w[:-1],np.ones(19)]),np.diff(w),rcond=None)[0][0]
    passed=bool(beta>0 and j0>lo and j1<=hi)
    direction=-1 if z[-2]>2 and .5<z[-1]<2 else (1 if z[-2]<-2 and -2<=z[-1]<-.5 else 0)
    candidate=direction if passed and alpha<0 and -np.log(2)/alpha<15 else 0
    row[label]=dict(beta=beta,trace0=j0,trace1=j1,z=z[-1],previous_z=z[-2],eligible=passed,entry_candidate=candidate,forecast_5obs_sd=(a*sum(b**k for k in range(5))+(b**5-1)*w[-1])/sd,training_last=str(history.index[-1].date()))
row['candidate_disagreement']=row['primary']['entry_candidate']!=row['shadow']['entry_candidate']
payload=json.dumps(row,allow_nan=False,indent=2)
with target.open('x') as f:f.write(payload+'\n')
print(target)
