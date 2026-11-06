"""Daily continuous-price research proxy. Run locally: python run_backtest.py."""
from pathlib import Path
import hashlib,json,warnings
import numpy as np
import pandas as pd
from statsmodels.tsa.vector_ar.vecm import coint_johansen
from statsmodels.tsa.stattools import adfuller
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parent
C=json.loads((ROOT/'settings.json').read_text())
VARIANTS={'gate_on_uncapped':(True,None),'gate_on_1pct':(True,.01),'gate_on_2pct':(True,.02),'gate_on_5pct':(True,.05),'gate_off_2pct_diagnostic':(False,.02)}

def prepare():
 d=pd.read_csv(ROOT/'raw/wrds_continuous.csv');d.Date_=pd.to_datetime(d.Date_)
 keys=['CalcSeriesCode','Date_'];cols=['Open_','High','Low','Settlement','Volume','OpenInterest']
 assert not d.groupby(keys)[cols].nunique(dropna=False).gt(1).any().any(),'Conflicting daily records'
 daily=d[keys+cols].drop_duplicates(keys)
 meta=d[d['_NAME_'].eq('Value_')][keys+['CMONTH']]
 assert not meta.groupby(keys).CMONTH.nunique().gt(1).any()
 daily=daily.merge(meta.drop_duplicates(keys),on=keys,how='left',validate='one_to_one')
 parts=[]
 for code,scale,leg in zip(C['codes'],C['scales'],['A','B']):
  p=daily[daily.CalcSeriesCode.eq(code)].set_index('Date_')[['Settlement','Volume','CMONTH']].sort_index()
  p.Settlement*=scale;p.columns=[leg+'_'+c for c in p];parts.append(p)
 x=pd.concat(parts,axis=1,sort=True).sort_index();valid=x[['A_Settlement','B_Settlement']].gt(0).all(axis=1)
 excluded=x[~valid].copy();excluded.to_csv(ROOT/'processed/excluded_missing_prices.csv')
 x=x[valid & (x.index<=C['requested_end'])].copy()
 # Keep internal no-volume observations for marking, but do not end on a known nontrading record.
 last=x.index[x[['A_Volume','B_Volume']].gt(0).all(axis=1)][-1]
 x=x.loc[:last]
 for leg in ['A','B']:
  m=x[leg+'_CMONTH'];x[leg+'_roll']=m.notna()&m.shift().notna()&m.ne(m.shift())
 x.to_csv(ROOT/'processed/aligned_daily.csv',index_label='date')
 audit=dict(raw_rows=len(d),series_codes=sorted(map(int,d.CalcSeriesCode.unique())),aligned=len(x),first=str(x.index[0].date()),last=str(last.date()),warmup=int((x.index<C['start']).sum()),test=int((x.index>=C['start']).sum()),missing_contract_month={l:int(x[l+'_CMONTH'].isna().sum()) for l in ['A','B']},nonpositive_volume=int((~x[['A_Volume','B_Volume']].gt(0).all(axis=1)).sum()))
 (ROOT/'results/data_audit.json').write_text(json.dumps(audit,indent=2)+'\n');return x

def fit(history):
 h=np.log(history)
 with warnings.catch_warnings():
  warnings.simplefilter('ignore',np.exceptions.ComplexWarning)
  r=coint_johansen(h,0,1)
 assert np.max(np.abs(np.imag(r.eig)))<1e-8
 assert np.max(np.abs(np.imag(r.evec)))<1e-8
 vec=np.real(r.evec[:,0]);beta=-vec[1]/vec[0]
 spread=h[:,0]-beta*h[:,1]
 # Preserve estimated sign; negative beta is incompatible with this long/short strategy.
 ok=bool(r.lr1[0]>r.cvt[0,1] and r.lr1[1]<=r.cvt[1,1])
 out=dict(beta=float(beta),mu=float(spread.mean()),sigma=float(spread.std(ddof=1)),cointegrated=ok,trace0=float(r.lr1[0]),critical0=float(r.cvt[0,1]),trace1=float(r.lr1[1]),critical1=float(r.cvt[1,1]))
 for j,l in enumerate(['A','B']):
  out[l+'_adf_level_p']=float(adfuller(h[:,j],autolag='AIC',result_object=False)[1]);out[l+'_adf_diff_p']=float(adfuller(np.diff(h[:,j]),autolag='AIC',result_object=False)[1])
 return out

def half_life(p,beta):
 s=np.log(p[:,0])-beta*np.log(p[:,1]);alpha=np.linalg.lstsq(np.column_stack([s[:-1],np.ones(len(s)-1)]),np.diff(s),rcond=None)[0][0]
 return -np.log(2)/alpha if alpha<0 else np.inf

def simulate(x,gate=True,cap=.02):
 p=x[['A_Settlement','B_Settlement']].to_numpy();v=x[['A_Volume','B_Volume']].to_numpy();mult=np.array(C['multipliers'])
 adv=pd.DataFrame(v).rolling(C['volume_window'],min_periods=C['volume_window']).mean().to_numpy()
 start=x.index.searchsorted(C['start']);assert start>=C['train']
 nav=float(C['initial']);q=np.zeros(2);pending=None;pos=None;model=None;dirty=True;cool=0;total_cost=0;gross=0
 eq=[];trades=[];orders=[];models=[];signals=[];rejects=[]
 def fee(qty,px):return float(np.sum(abs(qty)*(C['commission']+C['slippage']*px*mult)))
 def record_order(i,qty,signal,action,cost,reason):
  orders.append(dict(date=x.index[i],signal_date=signal,action=action,qty_a=qty[0],qty_b=qty[1],price_a=p[i,0],price_b=p[i,1],cost=cost,reason=reason,participation_a=abs(qty[0])/v[i,0],participation_b=abs(qty[1])/v[i,1]))
 for i in range(start,len(x)):
  date=x.index[i]
  if pos:
   mark=float(np.dot(q*mult,p[i]-p[i-1]));nav+=mark;gross+=mark
   pos['rolls']+=int(x.iloc[i].A_roll or x.iloc[i].B_roll)
  if pending:
   action,sd,detail=pending;liquid=np.isfinite(v[i]).all() and (v[i]>0).all()
   if action=='entry':
    nq,direction=detail
    if liquid and (cap is None or (abs(nq)<=np.floor(cap*v[i])).all()):
     before=nav;cost=fee(nq,p[i]);nav-=cost;total_cost+=cost;q=nq
     pos=dict(date=date,before=before,direction=direction,rolls=0,qa=q[0],qb=q[1]);record_order(i,q,sd,'entry',cost,'signal')
    else:rejects.append(dict(date=date,reason='next_observation_capacity_or_volume'))
    pending=None
   elif liquid:
    cost=fee(q,p[i]);nav-=cost;total_cost+=cost;record_order(i,-q,sd,'exit',cost,detail)
    trades.append(dict(entry_date=pos['date'],exit_date=date,qty_a=pos['qa'],qty_b=pos['qb'],net_pnl=nav-pos['before'],holding_days=(date-pos['date']).days,roll_crossings=pos['rolls'],reason=detail))
    q=np.zeros(2);pos=None;pending=None;dirty=True
  if (i-start)%C['refresh']==0:dirty=True
  if pos is None and dirty:
   try:model=fit(p[i-C['train']:i]);error=''
   except (ValueError,np.linalg.LinAlgError,AssertionError) as exc:model=None;error=str(exc)
   models.append(dict(date=date,training_first=x.index[i-C['train']],training_last=x.index[i-1],error=error,**(model or {})));dirty=False
  z=np.nan
  if model and model['beta']>0 and model['sigma']>1e-10:
   beta=model['beta'];mu=model['mu'];sigma=model['sigma']
   def z_at(j):return (np.log(p[j,0])-beta*np.log(p[j,1])-mu)/sigma
   z=z_at(i);prev=z_at(i-1) # same fitted model for both sides of the crossing
   if pos and pending is None:
    reason='stop' if abs(z)>C['stop'] else ('max_holding' if (date-pos['date']).days>=C['max_hold'] else ('mean_reversion' if pos['direction']*z>=-C['exit'] else None))
    if reason:
     pending=('exit',date,reason)
     if reason=='stop':cool=int(np.sign(z))
   elif pos is None and pending is None:
    if cool and cool*z<=0:cool=0
    direction=-1 if prev>C['entry'] and C['exit']<z<C['entry'] else (1 if prev< -C['entry'] and -C['entry']<=z< -C['exit'] else 0)
    if direction and not cool and (model['cointegrated'] or not gate) and i<len(x)-1:
     hl=half_life(p[i-C['half_life_window']+1:i+1],beta)
     if hl<C['max_half_life'] and nav>0:
      # Current z to adverse boundary, with frozen model; an approximate risk budget, not guaranteed loss.
      distance=C['stop']+direction*z
      notion=min(nav*C['risk']/(distance*sigma),100_000_000.)
      desired=np.array([notion/(p[i,0]*mult[0]),beta*notion/(p[i,1]*mult[1])])
      scale=1.
      if cap is not None:
       if not np.isfinite(adv[i]).all():continue
       scale=min(1.,float(np.min(cap*adv[i]/desired)),C['max_gross_nav']*nav/float(np.sum(desired*p[i]*mult)))
      qty=np.floor(desired*scale)
      hedge=qty[1]*p[i,1]*mult[1]/(qty[0]*p[i,0]*mult[0]) if qty[0]>0 else np.nan
      accepted=bool((qty>=1).all() and abs(hedge/beta-1)<=C['hedge_tolerance'])
      signals.append(dict(date=date,z=z,previous_z=prev,beta=beta,half_life=hl,qty_a=qty[0],qty_b=qty[1],adv_a=adv[i,0],adv_b=adv[i,1],accepted=accepted))
      if accepted:pending=('entry',date,(qty*np.array([direction,-direction]),direction))
      else:rejects.append(dict(date=date,reason='integer_size_or_hedge_tolerance'))
  eq.append(dict(date=date,equity=nav,qty_a=q[0],qty_b=q[1],zscore=z,gross_notional=float(np.sum(abs(q)*p[i]*mult))))
 e=pd.DataFrame(eq).set_index('date');t=pd.DataFrame(trades,columns=['entry_date','exit_date','qty_a','qty_b','net_pnl','holding_days','roll_crossings','reason'])
 # Terminal positions are marked, never retroactively liquidated at the signal price.
 openpnl=nav-pos['before'] if pos else 0.
 assert np.isclose(nav,C['initial']+gross-total_cost,atol=1e-6)
 assert np.isclose(t.net_pnl.sum()+openpnl,nav-C['initial'],atol=1e-6)
 rets=e.equity.pct_change();rets.iloc[0]=e.equity.iloc[0]/C['initial']-1
 days=(e.index[-1]-pd.Timestamp(C['start'])).days
 summary=dict(start=str(e.index[0].date()),end=str(e.index[-1].date()),observations=len(e),total_return=nav/C['initial']-1,cagr=(nav/C['initial'])**(365.25/days)-1,sharpe=float(rets.mean()/rets.std()*np.sqrt(252)) if rets.std()>0 else None,max_drawdown=float((e.equity/e.equity.cummax().clip(lower=C['initial'])-1).min()),trades=len(t),win_rate=float(t.net_pnl.gt(0).mean()) if len(t) else None,avg_hold=float(t.holding_days.mean()) if len(t) else None,costs=total_cost,open_position=bool(pos),open_trade_pnl=openpnl,pending_at_end=bool(pending),max_gross_nav=float((e.gross_notional/e.equity).max()),passes=sum(m.get('cointegrated',False) for m in models),fits=len(models),rejected=len(rejects))
 frames=dict(equity=e,trades=t,models=pd.DataFrame(models),orders=pd.DataFrame(orders,columns=['date','signal_date','action','qty_a','qty_b','price_a','price_b','cost','reason','participation_a','participation_b']),signals=pd.DataFrame(signals,columns=['date','z','previous_z','beta','half_life','qty_a','qty_b','adv_a','adv_b','accepted']),rejections=pd.DataFrame(rejects,columns=['date','reason']))
 return frames,summary

def main():
 x=prepare();rows=[]
 for name,(gate,cap) in VARIANTS.items():
  frames,m=simulate(x,gate,cap);out=ROOT/'results'/name;out.mkdir(exist_ok=True)
  for key,frame in frames.items():frame.to_csv(out/(key+'.csv'),index=key=='equity')
  (out/'summary.json').write_text(json.dumps(m,indent=2,allow_nan=False)+'\n');rows.append(dict(variant=name,**m))
 pd.DataFrame(rows).to_csv(ROOT/'results/summary.csv',index=False)
 fig,axs=plt.subplots(2,1,figsize=(10,7),sharex=True)
 for row in rows:
  e=pd.read_csv(ROOT/'results'/row['variant']/'equity.csv',parse_dates=['date']).set_index('date')
  axs[0].plot(e.index,e.equity/C['initial'],label=row['variant']);axs[1].plot(e.index,100*(e.equity/e.equity.cummax().clip(lower=C['initial'])-1))
 axs[0].legend(fontsize=8);axs[0].set_title(C['pair']+' continuous-price proxy');axs[1].set_ylabel('Drawdown %');fig.tight_layout();fig.savefig(ROOT/'results/equity.png');plt.close(fig)
 manifest={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'raw/wrds_continuous.csv',ROOT/'settings.json',ROOT/'run_backtest.py']}
 (ROOT/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
 print(pd.DataFrame(rows).to_string(index=False))
if __name__=='__main__':main()
