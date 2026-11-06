"""Prepare existing repository data with the gold experiment's causal roll builder."""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / 'data/future/datasets/pdf14_databento_20261103'
sys.path.insert(0, str(ROOT / 'scripts'))
from build_databento_gold_csv import Contract, utc
from build_databento_commodity_csv import construct_front, validate_front


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(out, config):
    audit = out / 'data_audit'
    audit.mkdir(parents=True)
    source = BUNDLE / 'data/dated_contracts/RS_dated.csv.gz'
    raw = pd.read_csv(source, dtype={'instrument_id': str})
    assert set(raw.currency.dropna()) == {'CAD'}
    assert set(raw.unit_of_measure_qty.dropna()) == {20.0}
    assert set(raw.min_price_increment.dropna()) == {0.1}
    selected = raw.loc[raw.basic_research_eligible.eq(True)].copy()
    selected['date'] = pd.to_datetime(selected.bar_interval_start_utc, utc=True, format='mixed')
    selected['source_csv_row'] = selected.bar_source_csv_row
    assert not selected.duplicated(['instrument_id', 'date']).any()
    catalog = {}
    for iid, group in selected.groupby('instrument_id'):
        assert group[['raw_symbol','expiration','currency','unit_of_measure_qty']].nunique().max() == 1
        known = pd.to_datetime(group.metadata_known_at, utc=True, format='mixed').min()
        row = group.iloc[0]
        catalog[iid] = Contract(iid, row.raw_symbol, utc(row.expiration), known, known,
                                0, float(row.min_price_increment))
    result = construct_front(catalog, selected)
    validation = validate_front(result, catalog, selected)
    prefix_checks = []
    for cutoff in ('2024-06-01', '2025-06-01'):
        changed = selected.copy()
        changed.loc[changed.date >= utc(cutoff), ['open','high','low','close','volume']] *= 3
        rebuilt = construct_front(catalog, changed)['mapping']
        pd.testing.assert_frame_equal(result['mapping'].loc[lambda x:x.date < cutoff].reset_index(drop=True),
                                      rebuilt.loc[lambda x:x.date < cutoff].reset_index(drop=True))
        prefix_checks.append({'cutoff':cutoff, 'future_perturbation_prefix_unchanged':True})
    for name, frame in result.items():
        frame.to_csv(audit / f'RS_{name}.csv', index=False)
    mapping = result['mapping']
    rs = mapping[['date','open','high','low','close','volume']].copy()
    zwsource = ROOT / 'data/future/new_logic_prices/ZW_corrected.csv'
    zw = pd.read_csv(zwsource)
    common = sorted(set(rs.date) & set(zw.date))
    common = [d for d in common if pd.Timestamp(d).dayofweek < 5 and d <= config['evaluation_end']]
    history = [d for d in common if d < config['evaluation_start']]
    evaluation = [d for d in common if d >= config['evaluation_start']]
    assert len(history) >= 199 and evaluation
    dates = history[-199:] + evaluation
    inputs = out / 'inputs'
    inputs.mkdir()
    for symbol, frame in [('RS',rs),('ZW',zw)]:
        frame.set_index('date').loc[dates].to_csv(inputs / f'{symbol}.csv')
    fxsource = BUNDLE / 'data/fx/fred_fx_2022_to_20260410.csv'
    fx = pd.read_csv(fxsource)
    fx['rate'] = 1 / pd.to_numeric(fx.DEXCAUS, errors='coerce')
    fx = fx.dropna(subset=['rate']).sort_values('observation_date')
    assert (fx.rate > 0).all() and fx.observation_date.is_unique
    # Conservative declared research latency, not a claim of actual FRED release history.
    fx['assumed_available_date'] = pd.to_datetime(fx.observation_date) + pd.Timedelta(days=2)
    target = pd.DataFrame({'date':pd.to_datetime(dates)})
    paired_fx = pd.merge_asof(target, fx, left_on='date', right_on='assumed_available_date', direction='backward')
    assert paired_fx.rate.notna().all()
    paired_fx['age_days'] = (paired_fx.date-pd.to_datetime(paired_fx.observation_date)).dt.days
    assert paired_fx.age_days.between(2,10).all()
    paired_fx.to_csv(inputs / 'fx_asof.csv', index=False)
    manifest = {'source_hashes':{str(p.relative_to(ROOT)):sha(p) for p in [source,zwsource,fxsource]},
                'rs_validation':validation, 'prefix_checks':prefix_checks,
                'rs_source_rows':len(raw), 'rs_eligible_rows':len(selected),
                'warmup_observations':199, 'evaluation_observations':len(evaluation),
                'evaluation_start':evaluation[0], 'evaluation_end':evaluation[-1],
                'fx_max_age_days':int(paired_fx.age_days.max()),
                'input_hashes':{p.name:sha(p) for p in inputs.iterdir()}}
    (audit / 'validation.json').write_text(json.dumps(manifest,indent=2)+'\n')
    return manifest
