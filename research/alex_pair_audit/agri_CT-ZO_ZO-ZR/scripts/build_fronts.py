"""Build continuous front series for cotton (CT), oats (ZO) and rough rice (ZR) from the team's dated-contract
dataset (data branch: data/future/datasets/pdf14_databento_20261103), with the team's own roll function
`construct_front` from scripts/build_databento_commodity_csv.py (roll 5 days before expiry, or when the next
contract traded more than the front on the previous day within 60 days of expiry; forward ratio adjustment;
only information available before each date is used).
Usage: build_fronts.py <data_branch_root> <outdir>
Choices made here (not in the team's script, which only supports KE, ZM, ZS, ZW, SF):
  - cotton: the October contract is left out (0.1% of volume in the dataset);
  - cotton: ICE definitions carry no activation date, so eligibility starts at the first observed definition
    (the policy the team's script applies to ICE sugar)."""
import sys, json
import pandas as pd, numpy as np
root, out = sys.argv[1], sys.argv[2]
sys.path.insert(0, root + '/scripts')
import build_databento_commodity_csv as team
from build_databento_gold_csv import Contract, utc
P = root + '/data/future/datasets/pdf14_databento_20261103/data/dated_contracts/eligible_dated_contract_bars.csv.gz'
e = pd.read_csv(P, low_memory=False)
e = e[e.product_root.isin(['CT', 'ZO', 'ZR'])].copy()
e['date'] = pd.to_datetime(e.bar_interval_start_utc, utc=True).dt.normalize()
e['known'] = pd.to_datetime(e.metadata_known_at, utc=True)
e['instrument_id'] = e.instrument_id.astype(str)
summary = {}
for sym in ['CT', 'ZO', 'ZR']:
    x = e[e.product_root == sym].copy()
    if sym == 'CT':
        x = x[x.delivery_month.str[-2:] != '10']
    catalog = {}
    for iid, g in x.groupby('instrument_id'):
        r = g.iloc[0]; known = g.known.min()
        act = utc(r.activation) if isinstance(r.activation, str) and r.activation else known
        catalog[iid] = Contract(iid, r.raw_symbol, utc(r.expiration), act, known, 0, float(r.min_price_increment))
    bars = x[['instrument_id', 'date', 'open', 'high', 'low', 'close', 'volume']].copy()
    res = team.construct_front(catalog, bars)
    val = team.validate_front(res, catalog, bars)
    m, ev, ex = res['mapping'], res['events'], res['excluded']
    m.to_csv(f'{out}/{sym}_front_mapping.csv', index=False)
    ev.to_csv(f'{out}/{sym}_roll_events.csv', index=False)
    ex.to_csv(f'{out}/{sym}_excluded_dates.csv', index=False)
    m[['date', 'open', 'high', 'low', 'close', 'volume']].to_csv(f'{out}/{sym}.csv', index=False)
    # product-level volume per date (all contracts), for capacity checks
    tot = x.groupby('date').volume.sum(); tot.index = tot.index.strftime('%Y-%m-%d')
    tot.rename('total_volume').to_csv(f'{out}/{sym}_total_volume.csv')
    summary[sym] = dict(val, rolls=len(ev) - 1, reasons=ev.reason.value_counts().to_dict(),
                        factor_end=float(m.adjustment_factor.iloc[-1]), median_front_volume=float(m.volume.median()),
                        p10_front_volume=float(m.volume.quantile(.1)), excluded=ex.reason.value_counts().to_dict())
    print(sym, json.dumps(summary[sym], default=str))
    print(ev[['decision_time_utc', 'reason', 'old_raw_symbol', 'new_raw_symbol', 'old_anchor_close', 'new_anchor_close', 'factor_after']].to_string(index=False))
json.dump(summary, open(f'{out}/front_summary.json', 'w'), indent=1, default=str)
