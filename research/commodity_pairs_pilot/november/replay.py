"""Fixed-maturity November daily-close research replay. No broker orders."""
from pathlib import Path
import ast,json
import numpy as np
import pandas as pd
from scipy.linalg import eigh
R=Path(__file__).parent
source=ast.parse((R/'inputs/reference_audit.py').read_text())
exec(compile(ast.Module([n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=='model'],[]),'reference_audit','exec'))
pairs={'CB/ZO':('CBZ26.CME','ZOH27.CBT'),'DA/ZO':('DCZ26.CME','ZOH27.CBT'),'CL/HO':('CLF27.NYM','HOF27.NYM'),'HO/HO2':('HOF27.NYM','HOG27.NYM'),'CB/CSC':('CBF27.CME','CSCF27.CME'),'ZS/ZW':('ZSH27.CBT','ZWH27.CBT')}
points=dict(CBZ26=200,CBF27=200,DCZ26=2000,ZOH27=50,CLF27=1000,HOF27=42000,HOG27=42000,CSCF27=20000,ZSH27=50,ZWH27=50)
bars={}
for sym in sorted({s for legs in pairs.values() for s in legs}):
 d=json.loads((R/'inputs'/f'{sym}.json').read_text())['chart']['result'][0]
 date=pd.to_datetime(d['timestamp'],unit='s',utc=True).tz_convert('America/New_York').tz_localize(None).normalize()
 bars[sym]=pd.DataFrame(d['indicators']['quote'][0],index=date).sort_index().loc[:'2026-11-30']
 assert bars[sym].index.is_unique and bars[sym].close.dropna().gt(0).all()
pd.concat(bars,names=['symbol','date']).to_csv(R/'market_history.csv')
# Precompute signals causally. November starts flat and uses a fresh pre-November fit.
features={}; fits=[]; forecasts=[]
for pair,legs in pairs.items():
 p=pd.concat([bars[s].close for s in legs],axis=1).dropna()
 hist=p.loc[:'2026-10-31'].tail(200);assert len(hist)==200
 beta,a,b,sd,j0,j1=model(np.log(hist.values))
 mu=(np.log(hist.iloc[:,0])-beta*np.log(hist.iloc[:,1])).mean()
 fits.append([pair,*legs,hist.index[0],hist.index[-1],beta,j0,j1])
 v=pd.concat([bars[s].volume for s in legs],axis=1).reindex(p.index)
 spread=np.log(p.iloc[:,0])-beta*np.log(p.iloc[:,1])
 for day in p.loc['2026-11'].index:
  i=p.index.get_loc(day);z=(spread.iloc[i]-mu)/sd;prev=(spread.iloc[i-1]-mu)/sd
  w=spread.iloc[i-19:i+1].values
  alpha=np.linalg.lstsq(np.column_stack([w[:-1],np.ones(19)]),np.diff(w),rcond=None)[0][0]
  hl=-np.log(2)/alpha if alpha<0 else np.inf
  direction=-1 if prev>2 and .5<z<2 else (1 if prev< -2 and -2<=z<-.5 else 0)
  fc=(a*sum(b**k for k in range(5))+(b**5-1)*spread.iloc[i])/sd
  forecasts.append([day,pair,fc, (spread.iloc[i+5]-spread.iloc[i])/sd if i+5<len(p) else None])
  features[day,pair]=(beta,sd,j0>15.4943 and j1<=3.8415,z,hl,direction,p.iloc[i].to_numpy(),v.iloc[i].to_numpy(),v.iloc[i-19:i+1].mean(skipna=False).to_numpy())
pd.DataFrame(fits,columns='pair contract_A contract_B training_first training_last beta trace0 trace1'.split()).to_csv(R/'fits.csv',index=False)
pd.DataFrame(forecasts,columns='origin pair five_bar_forecast realized_if_available'.split()).to_csv(R/'forecasts.csv',index=False)
diagnostics=[]
for (day,pair),(beta,sd,rank,z,hl,d,px,vol,adv) in features.items():
 diagnostics.append([day,pair,beta,rank,z,hl,d,*px,*vol,*adv])
pd.DataFrame(diagnostics,columns='date pair beta rank_one z half_life crossing_direction price_A price_B volume_A volume_B adv_A adv_B'.split()).to_csv(R/'signal_details.csv',index=False)
logs=[];fills=[];curves=[];summ=[]
def run(initial,gate):
 nav=float(initial);pos={};pending={};prior={};cool={};days=sorted({k[0] for k in features})
 def notion(pair,px):return px*np.array([points[s.split('.')[0]] for s in pairs[pair]])
 for day in days:
  opening=nav
  for pair,(q,entered) in pos.items():
   f=features.get((day,pair))
   if f:nav+=np.dot(q,notion(pair,f[6]-prior[pair]))
  stopped=nav<=opening*.95
  def gross():
   return sum(np.dot(abs(q),notion(k,features[day,k][6] if (day,k) in features else prior[k])) for k,(q,_) in pos.items())
  for pair in sorted(pending,key=lambda k:pending[k][0]!='exit'):
   if (day,pair) not in features:continue
   action,q,signal=pending[pair];f=features[day,pair];px,vol=f[6:8];why='filled'
   if action=='entry' and (stopped or gross()+np.dot(abs(q),notion(pair,px))>2*nav):why='portfolio risk or gross limit'
   elif not np.all(np.isfinite(vol)&(vol>0)):why='no positive volume'
   elif action=='entry' and np.any(abs(q)>np.floor(.02*vol)):why='fill volume cap'
   if why=='filled':
    fee=np.dot(abs(q),2+.003*notion(pair,px));nav-=fee
    if action=='entry':pos[pair]=(q,day)
    else:pos.pop(pair)
    fills.append([initial,gate,signal,day,pair,action,*q,*px,fee,nav])
    stopped |= nav<=opening*.95
   logs.append([initial,gate,day,pair,'execution',why])
   if why=='filled' or action=='entry':del pending[pair]
  for pair in pairs:
   if (day,pair) not in features:continue
   beta,sd,rank,z,hl,d,px,vol,adv=features[day,pair];prior[pair]=px
   if pair in pos:
    q,entered=pos[pair]
    if stopped or abs(z)>4 or (day-entered).days>=40 or np.sign(q[0])*z>=-.5:
     pending[pair]=('exit',-q,day)
     if abs(z)>4:cool[pair]=np.sign(z)
    why='held or exit pending'
   else:
    if cool.get(pair,0)*z<=0:cool[pair]=0
    if stopped:why='daily stop'
    elif beta<=0:why='nonpositive hedge'
    elif gate and not rank:why='rank gate'
    elif not d:why='no entry crossing'
    elif cool.get(pair):why='cooldown'
    elif hl>=15:why='half-life'
    elif not np.isfinite(adv).all():why='missing trailing volume'
    else:
     leg=notion(pair,px);n=min(1e8,.05*nav/((4+d*z)*sd))
     want=n*np.array([1,beta])/leg
     qty=np.floor(want*max(0,min(1,np.min(.02*adv/want),(2*nav-gross())/np.dot(want,leg))))
     if min(qty)<1 or abs(qty[1]*leg[1]/(qty[0]*leg[0]*beta)-1)>.1:why='integer hedge or sizing'
     else:pending[pair]=('entry',qty*np.array([d,-d]),day);why='entry ticket'
   logs.append([initial,gate,day,pair,'decision',why])
  curves.append([initial,gate,day,nav,gross(),len(pos)])
 summ.append([initial,gate,nav,nav-initial,len(pos),len(pending)])
for cash in [10000,50000,100000]:
 for gate in [True,False]:run(cash,gate)
for file,rows,cols in [('decisions',logs,'initial gate date pair stage reason'),('fills',fills,'initial gate signal date pair action qty_A qty_B price_A price_B costs nav'),('equity',curves,'initial gate date nav gross open_pairs'),('summary',summ,'initial gate end_nav net_pnl open_pairs pending')]:
 df=pd.DataFrame(rows,columns=cols.split());df.to_csv(R/(file+'.csv'),index=False)
 if file in ['summary','fills']:print(df.to_string(index=False))
