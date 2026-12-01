"""Archive and inventory the public dated CME settlement responses."""
from pathlib import Path
import csv,datetime,json,urllib.request,urllib.parse,concurrent.futures
root=Path(__file__).parent
def fetch(job):
    sym,id,day=job
    url=f'https://www.cmegroup.com/CmeWS/mvc/Settlements/Futures/Settlements/{id}/FUT?'+urllib.parse.urlencode(dict(tradeDate=day.strftime('%m/%d/%Y'),pageSize=500))
    try:
        with urllib.request.urlopen(url,timeout=18) as r: body=r.read()
        obj=json.loads(body)
        path=root/'inputs'/f'CME_{sym}_{day}.json';path.write_bytes(body)
        return [sym,day,url,obj.get('tradeDate'),len(obj.get('settlements',[])),obj.get('dsHeader'),'']
    except Exception as e:return [sym,day,url,'',0,'',str(e)]
if __name__=='__main__':
    days=[datetime.date(2026,11,i) for i in range(1,31)]
    jobs=[(sym,id,d) for sym,id in [('CB',26),('DC',27),('ZO',331)] for d in days if d.weekday()<5]
    with concurrent.futures.ThreadPoolExecutor(5) as ex: rows=list(ex.map(fetch,jobs))
    with (root/'sources.csv').open('w') as f:
        w=csv.writer(f);w.writerow(['root','requested','url','returned','rows','product','error']);w.writerows(rows)
    print([(r[0],r[1],r[3],r[4]) for r in rows if r[4]][:10],sum(bool(r[-1]) for r in rows),'errors')
