"""Rebuild individual CL and HO contract price histories from the Bloomberg generic series
stored in doc/columbia/full_new_data.csv.  Usage: build_contracts.py <csv> <outdir>"""
import sys, pickle, pandas as pd, numpy as np
pd.set_option('display.width', 220, 'display.max_columns', 30, 'display.max_rows', 400)
csv, out = sys.argv[1], sys.argv[2]
df = pd.read_csv(csv, low_memory=False, dtype={'date': str})
ho = df[df.commodity == 'HO']; cl = df[df.commodity == 'CL']

def panel(d, ks, col):
    return pd.DataFrame({k: d[d.generic_index == k].reset_index(drop=True)[col] for k in ks})

# ---- HO: dated, 12 generics, quoted in cents/gal -> convert to $/gal
ho_dates = pd.to_datetime(ho[ho.generic_index == 1].reset_index(drop=True).date)
HO_P = panel(ho, range(1, 13), 'price') / 100.0; HO_P.index = ho_dates
HO_V = panel(ho, range(1, 13), 'volume'); HO_V.index = ho_dates
# ---- CL: generics 1..11 have NO dates. Row 0 = latest snapshot (2026-02-13), rows 1.. = 2020-01-01..2026-02-12
cl_idx = pd.DatetimeIndex([ho_dates.iloc[-1]] + list(ho_dates.iloc[:-1]))
CL_P = panel(cl, range(1, 12), 'price'); CL_P.index = cl_idx; CL_P = CL_P.sort_index()
CL_V = panel(cl, range(1, 12), 'volume'); CL_V.index = cl_idx; CL_V = CL_V.sort_index()
assert (CL_P.index == HO_P.index).all()
dates = HO_P.index
# ---- exchange holidays = weekdays on which every HO and CL generic is unchanged
flat = ((HO_P.diff() == 0).all(axis=1)) & ((CL_P.diff() == 0).all(axis=1))
holidays = set(dates[flat]); holidays.add(pd.Timestamp('2020-01-01'))
bdays = pd.DatetimeIndex([d for d in pd.bdate_range('2019-12-01', '2027-12-31') if d not in holidays])
print('holidays detected:', len(holidays), sorted(h.date().isoformat() for h in holidays)[:12], '...')

def prev_bday(d):  # last business day <= d
    return bdays[bdays <= d][-1]
def expiry_HO(y, m):   # delivery month (y,m): last business day of the preceding month
    first = pd.Timestamp(y, m, 1)
    return prev_bday(first - pd.Timedelta(days=1))
def expiry_CL(y, m):   # 3 business days before the 25th of the preceding month (or before the last bday preceding the 25th)
    pm = pd.Timestamp(y, m, 1) - pd.Timedelta(days=1)
    d25 = pd.Timestamp(pm.year, pm.month, 25)
    ref = d25 if d25 in bdays else prev_bday(d25)
    pos = bdays.get_loc(ref)
    return bdays[pos - 3]

MONTH = 'FGHJKMNQUVXZ'
def contracts(expf):
    rows = []
    for y in range(2020, 2028):
        for m in range(1, 13):
            rows.append((f'{MONTH[m-1]}{str(y)[2:]}', y, m, expf(y, m)))
    c = pd.DataFrame(rows, columns=['code', 'year', 'month', 'expiry']).sort_values('expiry').reset_index(drop=True)
    return c

def split(P, V, expf, root):
    c = contracts(expf)
    exp = c.expiry.values
    # front contract index on each date = first contract with expiry >= date (Bloomberg generic rolls after expiry)
    front = np.searchsorted(exp, dates.values, side='left')
    rec = {}
    for k in P.columns:
        ci = front + (k - 1)
        tmp = pd.DataFrame({'date': dates, 'ci': ci, 'close': P[k].values, 'volume': V[k].values, 'gen': k})
        for i, g in tmp.groupby('ci'):
            rec.setdefault(i, []).append(g)
    vault = {}
    for i, parts in rec.items():
        g = pd.concat(parts).sort_values('date').drop_duplicates('date')
        g = g[~g.date.isin(holidays)]
        name = root + c.code[i]
        vault[name] = dict(code=name, expiry=pd.Timestamp(c.expiry[i]), data=g[['date', 'close', 'volume', 'gen']].reset_index(drop=True))
    return vault, front, c

HOv, HOfront, HOc = split(HO_P, HO_V, expiry_HO, 'HO')
CLv, CLfront, CLc = split(CL_P, CL_V, expiry_CL, 'CL')

# ---- validation 1: data-driven roll detection must agree with the rule-based expiry calendar
def detect(P):
    L = np.log(P.where(P > 0)); ks = list(P.columns)
    noroll = (L[ks[:-1]] - L[ks[:-1]].shift(1))
    roll = pd.DataFrame(L[ks[:-1]].values - L[ks[1:]].shift(1).values, index=P.index, columns=ks[:-1])
    return dates[(roll.std(axis=1) < noroll.std(axis=1)).values]
for nm, P, front in [('HO', HO_P, HOfront), ('CL', CL_P, CLfront)]:
    rule = set(dates[1:][np.diff(front) > 0]); det = set(detect(P))
    print(f'{nm}: rule-based roll days={len(rule)}  data-detected={len(det)}  both={len(rule & det)}  rule-only={sorted(d.date().isoformat() for d in rule-det)[:8]}  detected-only={sorted(d.date().isoformat() for d in det-rule)[:8]}')
# ---- validation 2: each rebuilt contract must be internally smooth (no jumps from mis-assignment)
for nm, v in [('HO', HOv), ('CL', CLv)]:
    worst = []
    for k, x in v.items():
        d = x['data']; r = np.log(d.close.where(d.close > 0)).diff().abs()
        if len(d) > 30: worst.append((float(r.max()), k, d.date[r.idxmax()].date().isoformat()))
    worst.sort(reverse=True); print(nm, 'largest 1-day |log return| inside a rebuilt contract:', [(round(a, 3), b, c) for a, b, c in worst[:5]], ' n contracts', len(v))
print('example HOG26 tail:'); print(HOv['HOG26']['data'].tail(4).to_string())
print('example CLK20 tail:'); print(CLv['CLK20']['data'].tail(4).to_string())
pickle.dump(dict(HO=HOv, CL=CLv, HO_P=HO_P, CL_P=CL_P, HO_V=HO_V, CL_V=CL_V, holidays=holidays, HOc=HOc, CLc=CLc), open(out + '/contracts.pkl', 'wb'))
print('saved', out + '/contracts.pkl')
