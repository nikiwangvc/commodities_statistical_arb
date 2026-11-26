"""Independent checks on the reruns (none of them uses the strategy code).

1. Timing. Step 0: price_b on a date equals leg B's close of the previous date. Step 1: of the same date.
2. Fills. Step 1: every fill is at the close of its own leg on the fill date, one paired date after the signal.
3. Actual contracts. For one pair, the profit of every trade is recomputed from the dated contract bars
   (contracts actually held, rolled the day before each roll date at constant notional) and compared with
   the engine's profit on the adjusted series.
Usage: verify.py <data_branch_root> <ladder_outdir> <series_dir> [PAIR_FOR_CHECK_3]
"""
import os, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pairs import PAIRS, POINT_VALUE
root, out, series = sys.argv[1], sys.argv[2], sys.argv[3]
pair3 = sys.argv[4] if len(sys.argv) > 4 else 'CL_HO'
rows = []
for pair, (a, b, _) in PAIRS.items():
    B = pd.read_csv(f'{out}/inputs/{pair}/{b}.csv', dtype={'date': str}).set_index('date').close
    Acl = pd.read_csv(f'{out}/inputs/{pair}/{a}.csv', dtype={'date': str}).set_index('date').close
    r = dict(pair=pair)
    for step in ['0_as_delivered', '1_timing']:
        t = pd.read_csv(f'{out}/runs/{pair}/{step}/timeseries.csv'); t['date'] = t.iloc[:, 0].astype(str).str[:10]
        t = t.set_index('date'); pb = t.price_b.dropna()
        same = np.isclose(pb, B.reindex(pb.index), rtol=0, atol=1e-5).mean()
        prev = np.isclose(pb, B.shift(1).reindex(pb.index), rtol=0, atol=1e-5).mean()
        r[f'{step}_b_same_date'], r[f'{step}_b_previous_date'] = round(same, 4), round(prev, 4)
    f = pd.read_csv(f'{out}/runs/{pair}/1_timing/nt_fills.csv')
    f['fill_date'] = f.ts_last.str[:10]; f['signal_date'] = f.ts_init.str[:10]
    close = {a: Acl, b: B}; idx = list(B.index)
    ok_px = [abs(x.avg_px - close[x.instrument_id.split('.')[0]].get(x.fill_date, np.nan)) < 1e-4 for x in f.itertuples()]
    ok_lag = [x.fill_date in idx and x.signal_date in idx and idx.index(x.fill_date) - idx.index(x.signal_date) == 1 for x in f.itertuples()]
    r['fills'], r['fills_at_close_of_fill_date'], r['fills_one_pair_after_signal'] = len(f), int(sum(ok_px)), int(sum(ok_lag))
    rows.append(r)
v = pd.DataFrame(rows); v.to_csv(f'{out}/verify_timing.csv', index=False)
pd.set_option('display.width', 250); print(v.to_string(index=False))

# ── check 3: trade profit on the dated contracts ─────────────────────────────────────────────────────────
a, b, _ = PAIRS[pair3]
e = pd.read_csv(root + '/data/future/datasets/pdf14_databento_20261103/data/dated_contracts/eligible_dated_contract_bars.csv.gz', low_memory=False)
e['date'] = pd.to_datetime(e.bar_interval_start_utc, utc=True, format='ISO8601').dt.strftime('%Y-%m-%d')
dated = e.set_index(['raw_symbol', 'date']).close
f = pd.read_csv(f'{out}/runs/{pair3}/1_timing/nt_fills.csv'); f['date'] = f.ts_last.str[:10]
f['sym'] = f.instrument_id.str.split('.').str[0]; f['signed'] = np.where(f.side == 'BUY', 1, -1) * f.filled_qty
res = []
for sym in (a, b):
    m = pd.read_csv(f'{series}/{sym}_market.csv', dtype={'date': str}).set_index('date'); dates = list(m.index)
    ff = f[f.sym == sym].sort_values('date'); pos, start = 0.0, None
    for x in ff.itertuples():
        if pos == 0.0:
            start, q = x.date, x.signed; pos = q; entry_px = x.avg_px; continue
        # exit: engine profit on the adjusted series
        engine = q * POINT_VALUE[sym] * (x.avg_px - entry_px)
        # actual contracts: q * factor contracts of the contract held, rolled the day before each roll date
        held = dates[dates.index(start): dates.index(x.date) + 1]; actual = 0.0
        for d0, d1 in zip(held[:-1], held[1:]):
            s1 = m.raw_symbol[d1]                                   # contract held over (d0, d1]
            actual += q * m.adjustment_factor[d1] * POINT_VALUE[sym] * (dated[(s1, d1)] - dated[(s1, d0)])
        res.append(dict(leg=sym, entry=start, exit=x.date, engine_qty=q, contracts_at_entry=round(q * m.adjustment_factor[start], 1),
                        rolls=int((m.raw_symbol[held] != m.raw_symbol[held].shift()).sum() - 1),
                        engine_profit=round(engine), dated_contract_profit=round(actual)))
        pos = 0.0
c = pd.DataFrame(res); c['difference'] = c.dated_contract_profit - c.engine_profit
c.to_csv(f'{out}/verify_dated_contracts_{pair3}.csv', index=False); print(c.to_string(index=False))
print('total engine %.0f, dated contracts %.0f, largest absolute difference %.0f' % (c.engine_profit.sum(), c.dated_contract_profit.sum(), c.difference.abs().max()))
