import sys, pickle, pandas as pd, numpy as np
pd.set_option('display.width', 220, 'display.max_rows', 200)
D = pickle.load(open(sys.argv[1], 'rb')); R = pickle.load(open(sys.argv[2], 'rb'))
raw = {}
for root in ['HO', 'CL']:
    raw[root] = {x['expiry'].strftime('%Y%m%d'): x['data'].set_index('date').close for x in D[root].values()}
def spurious(series, root):
    s = series.copy(); out = []
    for i in range(1, len(s)):
        c0, c1 = s.contract.iloc[i - 1], s.contract.iloc[i]
        if c0 == c1: continue
        d0, d1 = s.index[i - 1], s.index[i]
        r_series = np.log(s.close.iloc[i] / s.close.iloc[i - 1])
        new = raw[root][c1]
        if d0 in new.index and new[d0] > 0:
            r_true = np.log(new[d1] / new[d0]); out.append((d1, c0, c1, r_series - r_true))
    return pd.DataFrame(out, columns=['date', 'from', 'to', 'jump']).set_index('date')
for root in ['HO', 'CL']:
    for which in ['repo_front', 'repo_back', 'ok_front', 'ok_back']:
        j = spurious(R[root][which], root)
        a = j.jump.abs()
        print(f'{root} {which:11s}: contract switches={len(j):3d}  spurious jump at switch: mean|j|={a.mean()*100:6.3f}%  median={a.median()*100:6.3f}%  p90={a.quantile(.9)*100:6.3f}%  max={a.max()*100:6.3f}%')
# spread-level effect for HO/HO2 (beta = 1): repo vs correct
for root in ['HO']:
    for tag in ['repo', 'ok']:
        f, b = R[root][tag + '_front'], R[root][tag + '_back']
        sp = (np.log(f.close) - np.log(b.close)).dropna(); d = sp.diff().dropna()
        sw = (f.contract != f.contract.shift()).reindex(d.index).fillna(False) | (b.contract != b.contract.shift()).reindex(d.index).fillna(False)
        print(f'{root}/{root}2 [{tag}] log-spread daily change: std all days={d.std()*100:.3f}%  std on switch days={d[sw].std()*100:.3f}% (n={sw.sum()})  std other days={d[~sw].std()*100:.3f}%  | level std (whole sample)={sp.std()*100:.2f}%')
        w = sp['2023-11-20':]; dw = w.diff().dropna()
        print(f'      since 2023-11-20: daily-change std={dw.std()*100:.3f}%  200d rolling level std median={w.rolling(200).std().median()*100:.3f}%')
