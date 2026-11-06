"""Exploratory continuous-price proxy, not a physical-contract replication."""
import argparse, hashlib, json, sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parent
p=argparse.ArgumentParser();p.add_argument('--repo',default='/workspace/commodities_statistical_arb');args=p.parse_args()
sys.path.insert(0,args.repo)
from src.stats.johansen_calc import run_johansen_test
from src.engine.data.halflife import calculate_rolling_halflife_with_alpha
from src.engine.data.math_utils import dollar_neutral_qty
INITIAL=10_000_000.; START=pd.Timestamp('2023-11-20'); MULT=np.array([20000.,5000.])

def prepare():
 d=pd.read_csv(ROOT/'raw/wrds_continuous.csv');d['Date_']=pd.to_datetime(d.Date_)
 keys=['CalcSeriesCode','Date_'];fields=['Open_','High','Low','Settlement','Volume','OpenInterest']
 assert not d.groupby(keys)[fields].nunique(dropna=False).gt(1).any().any(), 'Conflicting duplicate prices'
 daily=d[keys+fields].drop_duplicates(keys)
 meta=d[d['_NAME_'].eq('Value_')][keys+['CMONTH']].drop_duplicates(keys)
 daily=daily.merge(meta,on=keys,how='left',validate='one_to_one')
 parts=[]
 for code,sym in [(1194,'CB'),(4733,'ZO')]:
  x=daily[daily.CalcSeriesCode.eq(code)].set_index('Date_')[['Settlement','Volume','CMONTH']]
  x.columns=[f'{sym}_{c}' for c in x]
  parts.append(x)
 x=parts[0].join(parts[1],how='inner').sort_index()
 x=x.dropna(subset=['CB_Settlement','ZO_Settlement'])
 assert (x[['CB_Settlement','ZO_Settlement']]>0).all().all()
 # Both original individual-contract exports specify E-02; assume same cents
 # convention for these corresponding continuous series pending vendor confirmation.
 x['CB']=x.CB_Settlement/100.;x['ZO']=x.ZO_Settlement/100.
 for sym in ['CB','ZO']:
  m=x[f'{sym}_CMONTH'];x[f'{sym}_roll']=m.notna()&m.shift().notna()&m.ne(m.shift())
 x.to_csv(ROOT/'processed/aligned_daily.csv',index_label='date')
 return x

def simulate(x,gate=True,slip=.003):
 prices=x[['CB','ZO']].to_numpy();vol=x[['CB_Volume','ZO_Volume']].to_numpy()
 start=int(x.index.searchsorted(START));assert start>=200
 nav=INITIAL;qty=np.zeros(2);pending=None;position=None;model=None;stale=False;prev_z=0.;cool=0
 records=[];trades=[];models=[];orders=[];signals=[];gross_total=cost_total=0.
 def cost(q,px):return float(np.sum(np.abs(q)*(2.+slip*px*MULT)))
 def close(i,reason):
  nonlocal nav,qty,position,cost_total
  fee=cost(qty,prices[i]);nav-=fee;cost_total+=fee
  trades.append(dict(entry_date=str(position['date'].date()),exit_date=str(x.index[i].date()),direction=position['direction'],qty_cb=abs(qty[0]),qty_zo=abs(qty[1]),net_pnl=nav-position['nav_before'],holding_days=(x.index[i]-position['date']).days,reason=reason,roll_crossings=position['rolls']))
  orders.append(dict(date=x.index[i],action='exit',qty_cb=-qty[0],qty_zo=-qty[1],cost=fee,reason=reason))
  qty=np.zeros(2);position=None
 for i in range(start,len(x)):
  date=x.index[i];px=prices[i];roll=bool(x.iloc[i].CB_roll or x.iloc[i].ZO_roll)
  if position:
   pnl=float(np.dot(qty*MULT,px-prices[i-1]));nav+=pnl;gross_total+=pnl
   position['rolls']+=int(roll)
  # Settlement-to-next-settlement proxy; execution requires both legs' volume >0.
  if pending and np.isfinite(vol[i]).all() and (vol[i]>0).all():
   action,signal_date,detail=pending
   if action=='exit' and position:close(i,detail)
   elif action=='entry' and position is None and i<len(x)-1:
    q,direction=detail;before=nav;fee=cost(q,px);nav-=fee;cost_total+=fee;qty=q
    position=dict(date=date,nav_before=before,direction=direction,rolls=0)
    orders.append(dict(date=date,signal_date=signal_date,action='entry',qty_cb=q[0],qty_zo=q[1],cost=fee,participation_cb=abs(q[0])/vol[i,0],participation_zo=abs(q[1])/vol[i,1]))
   pending=None
  elif pending and pending[0]=='entry':
   # Entry signal expires if its next observation cannot execute.
   pending=None
  if (i-start)%50==0:stale=True
  if position is None and (model is None or stale):
   history=pd.DataFrame(prices[i-200:i],columns=['A','B'])
   r=run_johansen_test(history,cv_level=95)
   if 'coint_vector' in r and abs(r['coint_vector'][0])>1e-12:
    beta=abs(-r['coint_vector'][1]/r['coint_vector'][0]);sp=np.log(history.A)-beta*np.log(history.B)
    model=(beta,float(sp.mean()),float(sp.std(ddof=1)),bool(r['is_cointegrated']))
   else:model=None
   stale=False
   models.append(dict(date=date,training_last=x.index[i-1],beta=model[0] if model else np.nan,mu=model[1] if model else np.nan,sigma=model[2] if model else np.nan,cointegrated=model[3] if model else False))
  z=np.nan
  if model and model[2]>1e-10:
   beta,mu,sigma,ok=model;z=(np.log(px[0])-beta*np.log(px[1])-mu)/sigma
   if position and pending is None:
    reason=None
    if abs(z)>4:reason='stop';cool=int(np.sign(z))
    elif (date-position['date']).days>=40:reason='max_holding'
    elif position['direction']*z>=-.5:reason='mean_reversion'
    if reason:pending=('exit',date,reason)
   elif position is None and pending is None:
    if cool and z*cool<=0:cool=0
    direction=-1 if prev_z>2 and .5<z<2 else (1 if prev_z< -2 and -2<=z<-.5 else 0)
    hf=calculate_rolling_halflife_with_alpha(pd.Series(prices[:i+1,0]),pd.Series(prices[:i+1,1]),beta,20)
    allowed=hf['is_mean_reverting'] and hf['half_life'] is not None and hf['half_life']<15
    if direction and not cool and (ok or not gate) and allowed and nav>0 and i<len(x)-1:
     qa,qb=dollar_neutral_qty(nav,.05,2,sigma,px[0],MULT[0],px[1],MULT[1],beta)
     q=np.array([round(qa)*direction,-round(qb)*direction],dtype=float)
     if np.abs(q).min()>=1:
      pending=('entry',date,(q,direction));signals.append(dict(date=date,z=z,beta=beta,half_life=hf['half_life'],direction=direction))
   prev_z=z
  if i==len(x)-1 and position:close(i,'terminal_mark_liquidation')
  records.append(dict(date=date,equity=nav,zscore=z,qty_cb=qty[0],qty_zo=qty[1],roll_change=roll,gross_notional=float(np.sum(abs(qty)*px*MULT))))
 eq=pd.DataFrame(records).set_index('date');ts=pd.DataFrame(trades,columns=["entry_date","exit_date","direction","qty_cb","qty_zo","net_pnl","holding_days","reason","roll_crossings"])
 assert np.isclose(nav,INITIAL+gross_total-cost_total,atol=.00001)
 assert np.isclose(ts.net_pnl.sum() if len(ts) else 0,nav-INITIAL,atol=.00001)
 assert np.isfinite(eq.equity).all() and not qty.any()
 # Include initial cash so first day's costs cannot disappear from performance.
 rets=eq.equity.pct_change();rets.iloc[0]=eq.equity.iloc[0]/INITIAL-1
 dd=eq.equity/eq.equity.cummax().clip(lower=INITIAL)-1
 days=(eq.index[-1]-START).days
 m=dict(variant='report_gate_on' if gate else 'gate_off_sensitivity',start=str(eq.index[0].date()),end=str(eq.index[-1].date()),observations=len(eq),total_return=nav/INITIAL-1,cagr=(nav/INITIAL)**(365.25/days)-1 if nav>0 else -1,sharpe=float(rets.mean()/rets.std(ddof=1)*np.sqrt(252)) if rets.std()>0 else 0.,max_drawdown=float(dd.min()),trades=len(ts),win_rate=float((ts.net_pnl>0).mean()) if len(ts) else None,avg_hold=float(ts.holding_days.mean()) if len(ts) else None,total_cost=cost_total,max_gross_nav=float((eq.gross_notional/eq.equity).max()),trades_crossing_roll=int(ts.roll_crossings.gt(0).sum()) if len(ts) else 0)
 return eq,ts,pd.DataFrame(models),pd.DataFrame(orders,columns=["date","signal_date","action","qty_cb","qty_zo","cost","participation_cb","participation_zo","reason"]),pd.DataFrame(signals,columns=["date","z","beta","half_life","direction"]),m

if __name__=='__main__':
 x=prepare();summary=[]
 for gate in [True,False]:
  eq,tr,mo,orders,signals,m=simulate(x,gate)
  out=ROOT/'results'/m['variant'];out.mkdir(parents=True,exist_ok=True)
  for name,df in [('equity',eq),('trades',tr),('models',mo),('orders',orders),('signals',signals)]:df.to_csv(out/f'{name}.csv',index=name=='equity')
  # Verify future perturbations cannot alter earlier equity or orders.
  cutoff=pd.Timestamp('2024-08-01');changed=x.copy();changed.loc[changed.index>=cutoff,['CB','ZO']]*=1.13
  eq2,*_=simulate(changed,gate)
  pd.testing.assert_frame_equal(eq.loc[eq.index<cutoff],eq2.loc[eq2.index<cutoff])
  fig,(a,b)=plt.subplots(2,1,figsize=(10,6),sharex=True)
  a.plot(eq.index,eq.equity/INITIAL);a.set_ylabel('Equity / initial cash');a.set_title(m['variant']+' — continuous-price proxy')
  b.plot(eq.index,(eq.equity/eq.equity.cummax().clip(lower=INITIAL)-1)*100);b.set_ylabel('Drawdown %');fig.tight_layout();fig.savefig(out/'equity.png');plt.close(fig)
  summary.append(m)
 pd.DataFrame(summary).to_csv(ROOT/'results/summary.csv',index=False)
 (ROOT/'results/validation.txt').write_text('PASS: daily duplicate-price consistency; positive settlements; >=200 prior observations; account P&L = gross marks minus explicit costs; closed-trade P&L reconciles to account; finite equity; no terminal positions; future-price perturbation leaves prior equity and positions unchanged (both variants).\n')
 print(pd.DataFrame(summary).to_string(index=False))
