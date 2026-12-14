"""Run the repository's own stitch_ratio() on real contract data and compare with a correct front/back roll.
Usage: stitch_test.py <repo_root> <contracts.pkl> <outdir>"""
import sys, pickle, importlib.util, types, datetime as _dt
import pandas as pd, numpy as np
repo, pk, out = sys.argv[1], sys.argv[2], sys.argv[3]
pd.set_option('display.width', 220, 'display.max_columns', 30, 'display.max_rows', 400)
D = pickle.load(open(pk, 'rb'))
spec = importlib.util.spec_from_file_location('stitcher_ratio', repo + '/src/brokers/ib/continuous/stitcher_ratio.py')
sr = importlib.util.module_from_spec(spec); spec.loader.exec_module(sr)
AS_OF = _dt.datetime(2026, 2, 14)          # pretend the download ran the day after the data ends
class _FakeDT(_dt.datetime):
    @classmethod
    def utcnow(cls): return AS_OF
sr.datetime = _FakeDT

def make_vault(v, months=6, trace=False):
    vault, rows = {}, []
    for name, x in v.items():
        d = x['data']; e = x['expiry']
        if len(d) == 0: continue
        start = e + pd.Timedelta(days=5) - pd.DateOffset(months=months)      # IB "6 M" window ending expiry+5d
        d = d[(d.date >= start) & (d.close > 0)].copy()
        if d.empty: continue
        key = e.strftime('%Y%m%d')
        f = pd.DataFrame({'date': d.date.values, 'open': d.close.values, 'high': d.close.values, 'low': d.close.values,
                          'close': d.close.values, 'volume': (float(key) if trace else d.volume.values)})
        vault[key] = f
        rows.append({'contract': types.SimpleNamespace(lastTradeDateOrContractMonth=key, localSymbol=name), 'expiry': e.to_pydatetime()})
    chain = pd.DataFrame(rows).sort_values('expiry').reset_index(drop=True)
    return vault, chain

def correct_stitch(v, events):
    """Front = nearest contract until its roll date, back = the next one; backward ratio adjustment at each roll."""
    byexp = {x['expiry'].strftime('%Y%m%d'): x['data'].set_index('date').close for x in v.values()}
    ev = sorted(events, key=lambda e: e['roll_date'])
    exps = sorted(byexp)
    segs_f, segs_b = [], []
    lo = pd.Timestamp('1900-01-01')
    for i, e in enumerate(ev):
        rd = pd.Timestamp(e['roll_date']); f, b = e['front_expiry'], e['back_expiry']
        segs_f.append((lo, rd, f)); segs_b.append((lo, rd, b)); lo = rd
    last_b = ev[-1]['back_expiry']; nxt = exps[exps.index(last_b) + 1]
    segs_f.append((lo, pd.Timestamp('2100-01-01'), last_b)); segs_b.append((lo, pd.Timestamp('2100-01-01'), nxt))
    def build(segs):
        parts = []; adj = 1.0
        for j in range(len(segs) - 1, -1, -1):
            a, b_, key = segs[j]; s = byexp[key]; s = s[(s.index >= a) & (s.index < b_) & (s > 0)]
            parts.append(pd.DataFrame({'close': s * adj, 'contract': key}))
            if j > 0:
                rd = a; old = byexp[segs[j - 1][2]]; new = byexp[key]
                po = old[old.index <= rd]; pn = new[new.index <= rd]
                adj *= float(pn.iloc[-1]) / float(po.iloc[-1])
        return pd.concat(parts).sort_index()
    return build(segs_f), build(segs_b)

res = {}
for root in ['HO', 'CL']:
    v = D[root]
    vault, chain = make_vault(v)
    front, back, events = sr.stitch_ratio(vault, chain, years=7, roll_days=5, method='ratio', return_events=True)
    vt, _ = make_vault(v, trace=True)
    ft, bt = sr.stitch_ratio(vt, chain, years=7, roll_days=5, method='ratio', forced_rolls=events)
    front = front.set_index('date'); back = back.set_index('date')
    front['contract'] = ft.set_index('date').volume.astype('int64').astype(str).reindex(front.index)
    back['contract'] = bt.set_index('date').volume.astype('int64').astype(str).reindex(back.index)
    cf, cb = correct_stitch(v, events)
    # rank of the contract actually used = how many expiries lie between the date and that contract (1 = true front)
    exps = np.array(sorted(pd.Timestamp(k) for k in vault))
    def rank(s):
        return pd.Series([int(np.searchsorted(exps, pd.Timestamp(c), 'left') - np.searchsorted(exps, d, 'left') + 1) for d, c in zip(s.index, s.contract)], index=s.index)
    front['rank'] = rank(front); back['rank'] = rank(back); cf['rank'] = rank(cf); cb['rank'] = rank(cb)
    res[root] = dict(repo_front=front, repo_back=back, ok_front=cf, ok_back=cb, events=events)
    print(f'===== {root}: {len(events)} roll events, reasons:', pd.Series([e["reason"] for e in events]).value_counts().to_dict())
    print(' repo "front" series: nearby-rank used (1=front month), share of days:', front['rank'].value_counts(normalize=True).sort_index().round(3).to_dict())
    print(' repo "back"  series: nearby-rank used (2=second month), share of days:', back['rank'].value_counts(normalize=True).sort_index().round(3).to_dict())
    print(' correct front rank:', cf['rank'].value_counts(normalize=True).sort_index().round(3).to_dict(), ' correct back rank:', cb['rank'].value_counts(normalize=True).sort_index().round(3).to_dict())
    print(' repo front rows', len(front), front.index[0].date(), front.index[-1].date(), '| correct front rows', len(cf), cf.index[0].date(), cf.index[-1].date())
    j = front.join(cf[['close', 'contract']], rsuffix='_ok', how='inner')
    print(' sample (repo close/contract vs correct close/contract):'); print(j[['close', 'contract', 'rank', 'close_ok', 'contract_ok']].iloc[[0, 200, 600, 1000, 1300, len(j) - 140, len(j) - 60, len(j) - 1]].round(4).to_string())
pickle.dump(res, open(out + '/stitched.pkl', 'wb')); print('saved')
