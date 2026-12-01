import urllib.request as u, json, concurrent.futures, pandas as pd
from pathlib import Path
R=Path(__file__).resolve().parent
symbols=['CLF27.NYM','HOF27.NYM','HOG27.NYM','CBZ26.CME','CBF27.CME','DCZ26.CME','DCF27.CME','ZOH27.CBT','CSCF27.CME','GCG27.CMX','ZWH27.CBT','ZSH27.CBT','HEG27.CME','LEG27.CME']
def fetch(s):
 for query in ['range=2y','range=1y']:
  url=f'https://query2.finance.yahoo.com/v8/finance/chart/{s}?{query}&interval=1d'
  try:
   obj=json.load(u.urlopen(u.Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=10));d=obj['chart']['result'][0]
   assert d['meta']['symbol']==s
   dates=pd.to_datetime(d['timestamp'],unit='s',utc=True)
   (R/'inputs'/f'{s}.json').write_text(json.dumps(obj))
   return (s,url,len(dates),str(dates.min()),str(dates.max()),'')
  except Exception as e:error=str(e)
 return (s,url,0,'','',error)
if __name__=='__main__':
 with concurrent.futures.ThreadPoolExecutor(5) as e:rows=list(e.map(fetch,symbols))
 df=pd.DataFrame(rows,columns=['symbol','url','rows','first','last','error']);df.to_csv(R/'download_audit.csv',index=False);print(df.to_string(index=False))
