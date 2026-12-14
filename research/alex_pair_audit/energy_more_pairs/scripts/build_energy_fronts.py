"""Rebuild individual CL, HO, XB and CO contracts from the Bloomberg generic series in doc/columbia/full_new_data.csv,
then build a true front-month continuous series for each root (correct contract assignment, backward ratio adjustment,
roll dates from the repository's own stitcher rule: volume crossover or five days before expiry).
Usage: build_energy_fronts.py <repo_root> <csv> <outdir>
Writes <outdir>/fronts/<SYM>.csv (date, open, high, low, close, volume of the contract held) and <outdir>/roll_checks.txt."""
import sys, os, pickle, importlib.util, types, datetime as _dt
import pandas as pd, numpy as np
pd.set_option('display.width', 220, 'display.max_columns', 30, 'display.max_rows', 400)
repo, csv, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out + '/fronts', exist_ok=True)
log = open(out + '/roll_checks.txt', 'w')
def P(*a):
    print(*a, flush=True); print(*a, file=log)

df = pd.read_csv(csv, low_memory=False, dtype={'date': str})
# quote scale: HO and XB in cents per gallon in the file, CL and CO in dollars per barrel
SCALE = {'HO': 0.01, 'XB': 0.01, 'CL': 1.0, 'CO': 1.0}
NGEN = {'HO': 12, 'XB': 12, 'CO': 12, 'CL': 11}

def panel(d, ks, col):
    return pd.DataFrame({k: d[d.generic_index == k].reset_index(drop=True)[col] for k in ks})

ho = df[df.commodity == 'HO']
ho_dates = pd.to_datetime(ho[ho.generic_index == 1].reset_index(drop=True).date)
dates = pd.DatetimeIndex(ho_dates)
PR, VO = {}, {}
for root in ['HO', 'XB', 'CO']:
    d = df[df.commodity == root]
    dd = pd.to_datetime(d[d.generic_index == 1].reset_index(drop=True).date)
    assert (dd.values == ho_dates.values).all(), root + ' dates differ from HO'
    PR[root] = panel(d, range(1, NGEN[root] + 1), 'price') * SCALE[root]; PR[root].index = dates
    VO[root] = panel(d, range(1, NGEN[root] + 1), 'volume'); VO[root].index = dates
# CL generics 1..11 have no dates: row 0 = latest snapshot, rows 1.. = 2020-01-01 onwards (checked on 5 November)
cl = df[df.commodity == 'CL']
cl_idx = pd.DatetimeIndex([ho_dates.iloc[-1]] + list(ho_dates.iloc[:-1]))
PR['CL'] = panel(cl, range(1, 12), 'price'); PR['CL'].index = cl_idx; PR['CL'] = PR['CL'].sort_index()
VO['CL'] = panel(cl, range(1, 12), 'volume'); VO['CL'].index = cl_idx; VO['CL'] = VO['CL'].sort_index()
assert (PR['CL'].index == dates).all()

flat = np.logical_and.reduce([(PR[r].diff() == 0).all(axis=1).values for r in ['HO', 'CL']])
holidays = set(dates[flat]); holidays.add(pd.Timestamp('2020-01-01'))
bdays = pd.DatetimeIndex([d for d in pd.bdate_range('2018-10-01', '2027-12-31') if d not in holidays])
P('holidays detected (US energy):', len(holidays))

def prev_bday(d):
    return bdays[bdays <= d][-1]
def expiry_HO(y, m):   # NYMEX HO and RB: last business day of the month preceding the delivery month
    return prev_bday(pd.Timestamp(y, m, 1) - pd.Timedelta(days=1))
def expiry_CL(y, m):   # NYMEX CL: 3 business days before the 25th of the preceding month (or the last bday before the 25th)
    pm = pd.Timestamp(y, m, 1) - pd.Timedelta(days=1)
    d25 = pd.Timestamp(pm.year, pm.month, 25)
    ref = d25 if d25 in bdays else prev_bday(d25)
    return bdays[bdays.get_loc(ref) - 3]
def expiry_CO(y, m):   # ICE Brent: last business day of the second month preceding the contract month (rule since 2016; to verify)
    first = pd.Timestamp(y, m, 1)
    pm2 = (first - pd.DateOffset(months=1)) - pd.Timedelta(days=1)       # last day of the second month preceding
    return prev_bday(pm2)
EXP = {'HO': expiry_HO, 'XB': expiry_HO, 'CL': expiry_CL, 'CO': expiry_CO}

MONTH = 'FGHJKMNQUVXZ'
def contracts(expf):
    rows = [(f'{MONTH[m-1]}{str(y)[2:]}', y, m, expf(y, m)) for y in range(2019, 2028) for m in range(1, 13)]
    return pd.DataFrame(rows, columns=['code', 'year', 'month', 'expiry']).sort_values('expiry').reset_index(drop=True)

def split(Pp, Vv, expf, root):
    c = contracts(expf); exp = c.expiry.values
    front = np.searchsorted(exp, dates.values, side='left')
    rec = {}
    for k in Pp.columns:
        ci = front + (k - 1)
        tmp = pd.DataFrame({'date': dates, 'ci': ci, 'close': Pp[k].values, 'volume': Vv[k].values, 'gen': k})
        for i, g in tmp.groupby('ci'):
            rec.setdefault(i, []).append(g)
    vault = {}
    for i, parts in rec.items():
        g = pd.concat(parts).sort_values('date').drop_duplicates('date')
        g = g[~g.date.isin(holidays)]
        vault[root + c.code[i]] = dict(code=root + c.code[i], expiry=pd.Timestamp(c.expiry[i]), data=g[['date', 'close', 'volume', 'gen']].reset_index(drop=True))
    return vault, front, c

def detect(Pp):
    L = np.log(Pp.where(Pp > 0)); ks = list(Pp.columns)
    noroll = (L[ks[:-1]] - L[ks[:-1]].shift(1))
    roll = pd.DataFrame(L[ks[:-1]].values - L[ks[1:]].shift(1).values, index=Pp.index, columns=ks[:-1])
    return dates[(roll.std(axis=1) < noroll.std(axis=1)).values]

V = {}
for root in ['HO', 'XB', 'CL', 'CO']:
    v, front, c = split(PR[root], VO[root], EXP[root], root)
    V[root] = v
    rule = set(dates[1:][np.diff(front) > 0]); det = set(detect(PR[root]))
    P(f'{root}: rule-based roll days={len(rule)} data-detected={len(det)} both={len(rule & det)} rule-only={sorted(d.date().isoformat() for d in rule - det)[:10]} detected-only={sorted(d.date().isoformat() for d in det - rule)[:10]}')
    worst = []
    for k, x in v.items():
        d = x['data']; r = np.log(d.close.where(d.close > 0)).diff().abs()
        if len(d) > 30: worst.append((float(r.max()), k, d.date[r.idxmax()].date().isoformat()))
    worst.sort(reverse=True); P(root, 'largest 1-day |log return| inside a rebuilt contract:', [(round(a, 3), b, c) for a, b, c in worst[:4]], 'n contracts', len(v))

# ---- roll dates from the repository stitcher, then a correct front series
spec = importlib.util.spec_from_file_location('stitcher_ratio', repo + '/src/brokers/ib/continuous/stitcher_ratio.py')
sr = importlib.util.module_from_spec(spec); spec.loader.exec_module(sr)
AS_OF = _dt.datetime(2026, 2, 14)
class _FakeDT(_dt.datetime):
    @classmethod
    def utcnow(cls): return AS_OF
sr.datetime = _FakeDT

def make_vault(v, months=6):
    vault, rows = {}, []
    for name, x in v.items():
        d = x['data']; e = x['expiry']
        start = e + pd.Timedelta(days=5) - pd.DateOffset(months=months)
        d = d[(d.date >= start) & (d.close > 0)].copy()
        if d.empty: continue
        key = e.strftime('%Y%m%d')
        vault[key] = pd.DataFrame({'date': d.date.values, 'open': d.close.values, 'high': d.close.values, 'low': d.close.values, 'close': d.close.values, 'volume': d.volume.values})
        rows.append({'contract': types.SimpleNamespace(lastTradeDateOrContractMonth=key, localSymbol=name), 'expiry': e.to_pydatetime()})
    return vault, pd.DataFrame(rows).sort_values('expiry').reset_index(drop=True)

def correct_front(v, events):
    byexp = {x['expiry'].strftime('%Y%m%d'): x['data'].set_index('date') for x in v.values()}
    ev = sorted(events, key=lambda e: e['roll_date'])
    segs, lo = [], pd.Timestamp('1900-01-01')
    for e in ev:
        rd = pd.Timestamp(e['roll_date']); segs.append((lo, rd, e['front_expiry'])); lo = rd
    segs.append((lo, pd.Timestamp('2100-01-01'), ev[-1]['back_expiry']))
    parts, adj = [], 1.0
    for j in range(len(segs) - 1, -1, -1):
        a, b_, key = segs[j]; s = byexp[key]; s = s[(s.index >= a) & (s.index < b_) & (s.close > 0)]
        parts.append(pd.DataFrame({'close': s.close * adj, 'raw_close': s.close, 'volume': s.volume, 'contract': key}))
        if j > 0:
            old = byexp[segs[j - 1][2]].close; new = byexp[key].close
            po = old[old.index <= a]; pn = new[new.index <= a]
            adj *= float(pn.iloc[-1]) / float(po.iloc[-1])
    return pd.concat(parts).sort_index()

for root in ['HO', 'XB', 'CL', 'CO']:
    vault, chain = make_vault(V[root])
    _, _, events = sr.stitch_ratio(vault, chain, years=7, roll_days=5, method='ratio', return_events=True)
    f = correct_front(V[root], events)
    f = f[f.index >= '2020-01-01']
    P(f'{root}: {len(events)} roll events', pd.Series([e["reason"] for e in events]).value_counts().to_dict(), 'front rows', len(f), f.index[0].date(), f.index[-1].date(),
      'largest 1-day |log return| of the adjusted front:', round(float(np.log(f.close).diff().abs().max()), 4))
    o = pd.DataFrame({'date': f.index.strftime('%Y-%m-%d'), 'open': f.close.values, 'high': f.close.values, 'low': f.close.values, 'close': f.close.values, 'volume': f.volume.fillna(0).values})
    o.to_csv(f'{out}/fronts/{root}.csv', index=False)
    pd.DataFrame({'date': f.index.strftime('%Y-%m-%d'), 'adj_close': f.close.values, 'raw_close': f.raw_close.values, 'volume': f.volume.values, 'contract_expiry': f.contract.values}).to_csv(f'{out}/fronts/{root}_front_mapping.csv', index=False)
pickle.dump(V, open(out + '/contracts.pkl', 'wb'))
P('done')
