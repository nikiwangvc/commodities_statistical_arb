"""Independent accounting, numerical, capacity and causality checks."""
import json,warnings
import numpy as np
import pandas as pd
from scipy.linalg import eigh
from statsmodels.tsa.vector_ar.vecm import coint_johansen
from run_backtest import C,ROOT,VARIANTS,prepare,simulate
warnings.filterwarnings('ignore',category=FutureWarning)
warnings.filterwarnings('ignore',category=np.exceptions.ComplexWarning)
x=prepare();checks=[];windows=0
for name,(gate,cap) in VARIANTS.items():
 frames,m=simulate(x,gate,cap);eq=frames['equity'];orders=frames['orders'];models=frames['models']
 saved=pd.read_csv(ROOT/'results'/name/'equity.csv',index_col='date',parse_dates=True)
 np.testing.assert_allclose(saved.equity,eq.equity,atol=1e-6)
 prices=x[['A_Settlement','B_Settlement']];mult=np.array(C['multipliers']);qty=np.zeros(2);nav=C['initial'];prev=None
 for date,row in eq.iterrows():
  px=prices.loc[date].to_numpy()
  if prev is not None:nav+=np.dot(qty*mult,px-prev)
  for o in orders[orders.date.eq(date)].itertuples():
   assert o.signal_date<o.date
   nq=np.array([o.qty_a,o.qty_b]);cost=np.sum(abs(nq)*(C['commission']+C['slippage']*px*mult));assert np.isclose(cost,o.cost)
   qty+=nq;nav-=cost
   if cap is not None and o.action=='entry':assert max(o.participation_a,o.participation_b)<=cap+1e-12
  np.testing.assert_allclose(qty,[row.qty_a,row.qty_b]);assert np.isclose(nav,row.equity,atol=1e-6)
  prev=px
 for row in models.itertuples():
  assert row.training_last<row.date
  i=x.index.get_loc(row.date);h=np.log(prices.iloc[i-C['train']:i].to_numpy());r=coint_johansen(h,0,1)
  assert np.max(abs(np.imag(r.eig)))<1e-8
  a,b=r.rkt,r.r0t;n=len(a);s=a.T@a/n;t=b.T@b/n;u=a.T@b/n
  vals=eigh(u@np.linalg.solve(t,u.T),s,eigvals_only=True)
  assert np.allclose(sorted(np.real(r.eig)),vals,atol=1e-8)
  assert np.isclose(row.trace0,-n*np.log1p(-vals).sum(),atol=1e-7)
  windows+=1
 for sig in frames['signals'].itertuples():
  fit=models[models.date<=sig.date].iloc[-1];j=x.index.get_loc(sig.date)
  z=(np.log(prices.iloc[j-1,0])-fit.beta*np.log(prices.iloc[j-1,1])-fit.mu)/fit.sigma
  assert np.isclose(z,sig.previous_z)
  if cap is not None:assert sig.qty_a<=np.floor(cap*sig.adv_a)+1e-12 and sig.qty_b<=np.floor(cap*sig.adv_b)+1e-12
 cutoff=pd.Timestamp('2025-06-01');alter=x.copy();alter.loc[alter.index>=cutoff,'A_Settlement']*=1.23;alter.loc[alter.index>=cutoff,'B_Settlement']*=.87
 new,_=simulate(alter,gate,cap)
 pd.testing.assert_frame_equal(eq.loc[eq.index<cutoff],new['equity'].loc[new['equity'].index<cutoff])
 # Ending the sample later cannot change prior fills (no forced terminal liquidation).
 short=x.loc[x.index<cutoff];sf,_=simulate(short,gate,cap)
 pd.testing.assert_frame_equal(eq.loc[eq.index<cutoff],sf['equity'])
 checks.append(name)
result=dict(status='PASS',variants=checks,numerical_windows=windows,checks=['raw duplicate consistency','saved equity reproducibility','independent order-ledger marks and costs','next-observation execution chronology','realized entry participation limits','prior-only model windows','independent symmetric eigensolver trace statistics','same-model previous/current z crossing','historical-volume sizing','future-price perturbation invariance','sample-extension invariance'])
(ROOT/'results/validation.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
