"""Run with Python, numpy, pandas, scipy and a clone containing f902183."""
import argparse
import io
import subprocess
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.linalg import eigh

OUT = Path(__file__).resolve().parent
START = pd.Timestamp("2023-11-20")
END = pd.Timestamp("2026-04-02")
ORIGIN = "f9021831a62500856a515c5524e871dd6bca72ef"
parser = argparse.ArgumentParser()
parser.add_argument("repository")
repo = parser.parse_args().repository

def read(path):
    return pd.read_csv(io.BytesIO(subprocess.check_output(
        ["git","-C",repo,"show",f"{ORIGIN}:{path}"])))

def model(history):
    # Constant, one lag of differences. Partial out the lagged difference.
    diff = np.diff(history,axis=0)
    design = np.column_stack([np.ones(len(diff)-1),diff[:-1]])
    def residual(y):
        return y-design@np.linalg.lstsq(design,y,rcond=None)[0]
    change, level = residual(diff[1:]), residual(history[1:-1])
    cross = level.T@change
    vals, vec = eigh(cross@np.linalg.solve(change.T@change,cross.T),level.T@level)
    trace = -len(change)*np.log1p(-vals)
    beta = -vec[1,-1]/vec[0,-1]
    spread = history[:,0]-beta*history[:,1]
    intercept, slope = np.linalg.lstsq(np.column_stack([np.ones(len(spread)-1),spread[:-1]]),spread[1:],rcond=None)[0]
    return beta,intercept,slope,spread.std(ddof=1),trace.sum(),trace[0]

def predictions(x):
    logs = np.log(x.to_numpy())
    start=x.index.searchsorted(START)
    rows=[]
    for i in range(start,len(x)):
        if (i-start)%50==0:
            beta,a,b,sd,j0,j1=model(logs[i-200:i])
            training_end=x.index[i-1]
        current=logs[i,0]-beta*logs[i,1]
        # Fixed five-observation horizon, score nonoverlapping blocks.
        if (i-start)%5==0:
            predicted=(a*sum(b**k for k in range(5))+(b**5-1)*current)/sd
            rows.append((x.index[i],training_end,beta,j0,j1,j0>15.4943 and j1<=3.8415 and beta>0,predicted,sd))
    return pd.DataFrame(rows,columns=['origin','training_end','beta','trace0','trace1','eligible','forecast','sd']).set_index('origin')

raw=read('research/cb_zo_wrds/raw/wrds_continuous.csv')
keys=['CalcSeriesCode','Date_']
assert raw.groupby(keys).Settlement.nunique(dropna=False).max()==1
wide=raw.drop_duplicates(keys).pivot(index='Date_',columns='CalcSeriesCode',values='Settlement')
wide.index=pd.to_datetime(wide.index)
all_rows=[]; counts=[]
for pair,code,scale in [('CB/ZO',1194,.01),('DA/ZO',25310,1.)]:
    x=wide[[code,20783]].mul([scale,.01]).dropna().sort_index().loc[:END]
    assert (x>0).all().all()
    pred=predictions(x)
    saved=read('research/'+pair.lower().replace('/','_')+'_wrds/results/gate_on_2pct/models.csv')
    for r in saved.itertuples():
        i=x.index.get_loc(pd.Timestamp(r.date))
        fit=model(np.log(x.iloc[i-200:i].to_numpy()))
        np.testing.assert_allclose([fit[0],fit[4],fit[5]],[r.beta,r.trace0,r.trace1],rtol=1e-6,atol=1e-7)
    counts.append((pair,len(saved),len(pred)))
    for date,row in pred.iterrows():
        # Recompute forecast with the complete suffix physically unavailable.
        check=predictions(x.loc[:date]).iloc[-1]
        pd.testing.assert_series_equal(row,check)
        i=x.index.get_loc(date)
        if i+5>=len(x):continue
        target=x.index[i+5]
        delta=np.log(x.iloc[i+5]/x.iloc[i])
        actual=(delta.iloc[0]-row.beta*delta.iloc[1])/row.sd
        all_rows.append(dict(pair=pair,origin=date,target=target,actual=actual,**row.to_dict()))
d=pd.DataFrame(all_rows)
d.to_csv(OUT/'forecasts.csv',index=False)
# Fold assignment uses target completion date. Keep only labels wholly within each block.
def period(date):
    return '2023–24' if date.year<=2024 else str(date.year)
d['period']=d.target.map(period)
results=[]
for pair,g in d.groupby('pair'):
    for label,part in [('All scored',g),*g[g.origin.map(period)==g.period].groupby('period')]:
        for group,sub in [('All windows',part),('Eligible windows',part[part.eligible])]:
            mse=(sub.actual-sub.forecast).pow(2).mean()
            base=sub.actual.pow(2).mean()
            results.append(dict(pair=pair,period=label,subset=group,n=len(sub),forecast_mse=mse,baseline_mse=base,skill=1-mse/base if base>0 else np.nan))
pd.DataFrame(results).to_csv(OUT/'scores.csv',index=False)
print(counts)
print(pd.DataFrame(results).to_string(index=False))
