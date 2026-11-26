"""Build, for every product of the April report that the team's data covers, the two files the fixed engine needs:

  <SYM>.csv         date, open, high, low, close, volume   (ratio-adjusted continuous series, engine input)
  <SYM>_market.csv  date, close, raw_close, volume, tick_size, raw_symbol, adjustment_factor
                    (actual contract price, volume and symbol for each date: costs, volume cap, rolls)

Sources (data branch):
  dated contracts  data/future/datasets/pdf14_databento_20261103 (CB, CSC, DC, ZO, ZR, CL, HO, RS, CC, CT)
  ZS, ZW           data/future/new_logic_prices/audit/<SYM>/contract_mapping.csv (team, same roll function)
  GC, GC2          data/future/new_logic_prices/<SYM>_corrected.csv (team; no contract mapping, so the
                   actual price is taken equal to the adjusted price and no roll is charged)

Front month: the team's own roll function construct_front (scripts/build_databento_commodity_csv.py): roll
5 days before expiry, or when the next contract traded more than the front on the previous day within 60
days of expiry; forward ratio adjustment; only information available before each date.
Second month (HO2): the next contract by expiry after the front of the same date, with the same adjustment.
Canola (RS) is quoted in Canadian dollars per tonne: converted to US dollars with the FRED rate of the day.
Only Monday to Friday UTC dates are kept (team protocol).

Usage: build_series.py <data_branch_root> <outdir>
"""
import json, sys
import numpy as np, pandas as pd

root, out = sys.argv[1], sys.argv[2]
sys.path.insert(0, root + '/scripts')
import build_databento_commodity_csv as team
from build_databento_gold_csv import Contract, utc

DS = root + '/data/future/datasets/pdf14_databento_20261103/data'
ROOTS = {'CB': 'CB', 'CSC': 'CSC', 'DC': 'DA', 'ZO': 'ZO', 'ZR': 'ZR', 'CL': 'CL', 'HO': 'HO', 'RS': 'RS', 'CC': 'CC', 'CT': 'CT'}
COLS = ['date', 'open', 'high', 'low', 'close', 'volume']
MCOLS = ['date', 'close', 'raw_close', 'volume', 'tick_size', 'raw_symbol', 'adjustment_factor']
summary = {}

def weekdays(df):
    d = pd.to_datetime(df['date'])
    return df[d.dt.dayofweek < 5].reset_index(drop=True)

def save(sym, m):
    m = weekdays(m)
    m[COLS].to_csv(f'{out}/{sym}.csv', index=False)
    m[MCOLS].to_csv(f'{out}/{sym}_market.csv', index=False)
    rolls = int((m.raw_symbol != m.raw_symbol.shift()).sum() - 1) if m.raw_symbol.astype(bool).any() else None
    summary[sym] = dict(rows=len(m), first=m.date.iloc[0], last=m.date.iloc[-1], rolls=rolls,
                        median_volume=float(m.volume.median()), factor_end=float(m.adjustment_factor.iloc[-1]))
    print(sym, summary[sym], flush=True)

e = pd.read_csv(DS + '/dated_contracts/eligible_dated_contract_bars.csv.gz', low_memory=False)
e['date'] = pd.to_datetime(e.bar_interval_start_utc, utc=True, format='ISO8601').dt.normalize()
e['known'] = pd.to_datetime(e.metadata_known_at, utc=True, format='ISO8601')
e['instrument_id'] = e.instrument_id.astype(str)
fx = pd.read_csv(DS + '/fx/fred_fx_2022_to_20260410.csv', na_values=['.', ''])
fx['date'] = pd.to_datetime(fx.observation_date).dt.strftime('%Y-%m-%d')
cad = fx.set_index('date').DEXCAUS.astype(float).ffill()

for product, sym in ROOTS.items():
    x = e[e.product_root == product].copy()
    if product == 'CT':
        x = x[x.delivery_month.str[-2:] != '10']          # October cotton: 0.1% of volume
    catalog = {}
    for iid, g in x.groupby('instrument_id'):
        r = g.iloc[0]; known = g.known.min()
        act = utc(r.activation) if isinstance(r.activation, str) and r.activation else known
        catalog[iid] = Contract(iid, r.raw_symbol, utc(r.expiration), act, known, 0, float(r.min_price_increment))
    bars = x[['instrument_id', 'date', 'open', 'high', 'low', 'close', 'volume']].copy()
    res = team.construct_front(catalog, bars)
    m = res['mapping'].copy()
    if product == 'RS':                                    # Canadian dollars per tonne to US dollars per tonne
        rate = m.date.map(cad).ffill().bfill().astype(float)
        for c in ['open', 'high', 'low', 'close', 'raw_close']:
            m[c] = (m[c] / rate).round(6)
        m['tick_size'] = (m['tick_size'] / rate).round(6)
    save(sym, m)

    if product == 'HO':                                    # second month: next expiry after the front
        lookup = {(r.instrument_id, r.date): r for r in bars.itertuples()}
        ranked = sorted(catalog, key=lambda i: (catalog[i].expiration, i))
        rows, factor, prev = [], 1.0, None
        for r in res['mapping'].itertuples():
            at = utc(r.date); later = ranked[ranked.index(r.instrument_id) + 1:]
            sec = next((i for i in later if (i, at) in lookup), None)
            if sec is None:
                continue
            if prev is not None and sec != prev:
                # ratio adjustment on the last date before `at` where both contracts have a bar
                common = [d for (i, d) in lookup if i == prev and d < at and (sec, d) in lookup]
                if common:
                    d0 = max(common); factor *= lookup[(prev, d0)].close / lookup[(sec, d0)].close
            prev = sec; b = lookup[(sec, at)]
            rows.append(dict(date=r.date, open=round(b.open * factor, 6), high=round(b.high * factor, 6),
                             low=round(b.low * factor, 6), close=round(b.close * factor, 6), raw_close=float(b.close),
                             volume=int(b.volume), tick_size=catalog[sec].tick_size, raw_symbol=catalog[sec].raw_symbol,
                             adjustment_factor=factor))
        save('HO2', pd.DataFrame(rows))

for sym in ['ZS', 'ZW']:
    save(sym, pd.read_csv(f'{root}/data/future/new_logic_prices/audit/{sym}/contract_mapping.csv'))
for sym, tick in [('GC', 0.1), ('GC2', 0.1)]:
    m = pd.read_csv(f'{root}/data/future/new_logic_prices/{sym}_corrected.csv')
    m['raw_close'] = m.close; m['tick_size'] = tick; m['raw_symbol'] = ''; m['adjustment_factor'] = 1.0
    save(sym, m)
json.dump(summary, open(f'{out}/series_summary.json', 'w'), indent=1)
