from pathlib import Path
import pandas as pd,numpy as np,json
r=Path(__file__).parent
h=pd.read_csv(r/'market_history.csv')
m=pd.read_csv(r/'inputs/cme_november_check.csv')
checks=[]
for sym,root,month in [('DCZ26.CME','DC','DEC 26'),('CBZ26.CME','CB','DEC 26'),('ZOH27.CBT','ZO','MAR 27')]:
 j=h[h.symbol==sym].merge(m[(m.symbol==root)&(m.month==month)],on='date',suffixes=('_yahoo','_cme')).dropna(subset=['close','settlement'])
 j['price_delta']=j.close-j.settlement
 checks.append(j)
j=pd.concat(checks);j.to_csv(r/'overlap_check.csv',index=False)
d=pd.read_csv(r/'decisions.csv');s=pd.read_csv(r/'summary.csv');z=pd.read_csv(r/'signal_details.csv')
assert h.date.max()=='2026-11-30' and not h.duplicated(['symbol','date']).any()
assert (pd.read_csv(r/'fits.csv').training_last=='2026-10-30').all()
assert not z.rank_one.any() and len(s)==6 and (s.net_pnl==0).all()
assert not (d.reason=='entry ticket').any() and pd.read_csv(r/'fills.csv').empty
print(len(z),len(j),j.price_delta.abs().max())
