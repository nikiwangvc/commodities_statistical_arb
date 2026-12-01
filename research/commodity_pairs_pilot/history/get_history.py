from pathlib import Path
import pandas as pd,json,urllib.request as u,concurrent.futures
R=Path(__file__).parent
def fetch(s):
 url=f'https://query2.finance.yahoo.com/v8/finance/chart/{s}=F?period1=946684800&period2=1796083200&interval=1d'
 try:
  obj=json.load(u.urlopen(u.Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=20))['chart']['result'][0];m=obj['meta'];q=pd.DataFrame(obj['indicators']['quote'][0],index=pd.to_datetime(obj['timestamp'],unit='s',utc=True).tz_convert(m['exchangeTimezoneName']).tz_localize(None).normalize());q.index.name='date';q.to_csv(R/(s+'.csv'));return [s,m.get('longName',m.get('shortName')),q.close.first_valid_index(),q.close.last_valid_index(),len(q),url,'']
 except Exception as e:return [s,'','','',0,url,str(e)]
with concurrent.futures.ThreadPoolExecutor(5) as pool:d=pd.DataFrame(pool.map(fetch,['CB','DC','ZO','CL','HO','CSC','ZS','ZW']),columns=['symbol','label','first','last','rows','url','error'])
print(d.iloc[:,:5]);d.to_csv(R/'sources.csv',index=False)
