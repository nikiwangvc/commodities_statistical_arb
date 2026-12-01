from pathlib import Path
import pandas as pd,numpy as np,ast
from scipy.linalg import eigh
R=Path(__file__).parent
tree=ast.parse((R/'reference_audit.py').read_text())
exec(compile(ast.Module([n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='model'],[]),'audit','exec'))
cuts={95:(15.4943,3.8415),90:(13.4294,2.7055)}
def accepted(f,c):
 beta,a,b,sd,j0,j1=f;lo,hi=cuts[c]
 return beta>0 and j0>lo and j1<=hi
fixed=pd.read_csv(R/'fixed_history.csv',parse_dates=['date']).pivot(index='date',columns='symbol',values='close')
named={'CB/ZO':('CBZ26.CME','ZOH27.CBT'),'DA/ZO':('DCZ26.CME','ZOH27.CBT'),'CB/CSC':('CBF27.CME','CSCF27.CME'),'CL/HO':('CLF27.NYM','HOF27.NYM'),'HO/HO2':('HOF27.NYM','HOG27.NYM'),'ZS/ZW':('ZSH27.CBT','ZWH27.CBT')}
root={'CB/ZO':('CB','ZO'),'DA/ZO':('DC','ZO'),'CB/CSC':('CB','CSC'),'CL/HO':('CL','HO'),'ZS/ZW':('ZS','ZW')}
pan=pd.concat({s:pd.read_csv(R/(s+'.csv'),index_col='date',parse_dates=True).close for legs in root.values() for s in legs},axis=1)
rows=[];fore=[]
for typ,panel,mapping in [('dated',fixed,named),('root',pan,root)]:
 for pair,legs in mapping.items():
  x=panel[list(legs)].dropna().sort_index();assert x.index.is_unique
  hist=x.loc[:'2026-10-31']
  for n in [200,400,'since2022','since2012']:
   h=hist.tail(n) if isinstance(n,int) else hist.loc[n[-4:]+'-01-01':]
   if (isinstance(n,int) and len(h)<n) or (isinstance(n,str) and (typ=='dated' or (h.index[0]-pd.Timestamp(n[-4:]+'-01-01')).days>10)):continue
   if h.min().min()<=0:
    rows.append([typ,pair,n,len(h),None,None,None,None,None,None,None,'nonpositive price in log fit']);continue
   f=model(np.log(h.values));beta,a,b,sd,j0,j1=f;sp=np.log(x.iloc[:,0])-beta*np.log(x.iloc[:,1]);mu=(np.log(h.iloc[:,0])-beta*np.log(h.iloc[:,1])).mean()
   z=(sp-mu)/sd;prev=z.shift();cross=(((prev>2)&(z>.5)&(z<2))|((prev< -2)&(z>=-2)&(z<-.5)))
   qualifying=0
   for day in cross.loc['2026-11'][cross.loc['2026-11']].index:
    w=sp.loc[:day].tail(20).values;alpha=np.linalg.lstsq(np.column_stack([w[:-1],np.ones(19)]),np.diff(w),rcond=None)[0][0]
    qualifying+=int(alpha<0 and -np.log(2)/alpha<15)
   rows.append([typ,pair,n,len(h),beta,j0,j1,accepted(f,95),accepted(f,90),qualifying*accepted(f,95),qualifying*accepted(f,90),'pre-sizing candidate observations'])
  if typ=='root':
   # Chronological evaluation: original horizon and refit cadence; non-overlapping targets.
   start=x.index.searchsorted('2012-01-01')
   for n in [200,400]:
    for i in range(start,len(x)-5,5):
     if x.index[i+5]>=pd.Timestamp('2026-11-01'):break
     j=i-(i-start)%50;h=x.iloc[j-n:j]
     if len(h)!=n or h.min().min()<=0 or x.iloc[i:i+6].min().min()<=0:continue
     beta,a,b,sd,j0,j1=f=model(np.log(h.values))
     p=np.log(x.iloc[[i,i+5]].values);sp=p[:,0]-beta*p[:,1]
     pred=(a*sum(b**k for k in range(5))+(b**5-1)*sp[0])/sd
     fore.append([pair,n,x.index[i],x.index[i+5],pred,(sp[1]-sp[0])/sd,accepted(f,95),accepted(f,90)])
df=pd.DataFrame(rows,columns='series pair window n beta trace0 trace1 eligible95 eligible90 candidates95 candidates90 status'.split());df.to_csv(R/'november.csv',index=False)
g=pd.DataFrame(fore,columns='pair window origin target forecast actual gate95 gate90'.split());g.to_csv(R/'past_forecasts.csv',index=False)
res=[]
for span,l,h in [('2012–2021','2012','2022'),('2022–Oct2026','2022','2026-11')]:
 for (pair,n),d in g[(g.origin>=l)&(g.target<h)].groupby(['pair','window']):
  for c in ['gate95','gate90']:
   sub=d[d[c]];res.append([span,pair,n,c,len(sub),1-((sub.forecast-sub.actual)**2).sum()/(sub.actual**2).sum() if len(sub) else None])
pd.DataFrame(res,columns='period pair window gate forecasts mse_skill'.split()).to_csv(R/'past_scores.csv',index=False)
print(df[['series','pair','window','eligible95','eligible90','candidates95','candidates90']].to_string(index=False))
