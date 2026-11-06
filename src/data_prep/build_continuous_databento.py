"""Offline Databento continuous futures, with atomic front/back ratio rolls.

Reimplements the IB stitcher's 60-calendar-day expiry scan and positive-front
volume crossover, without importing broker code. Calendar triggers use the first
observed product weekday on/after expiry minus five days. Rolls take effect on
that date; historical OHLC is multiplied by new/old common-date closes at or
before it (never forward overlap). No fills; UTC daily bars are not settlements.
Definition quantities times the dataset's native quote-to-USD factor give point
values; display_factor and min_price_increment_amount are not USD point values.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

PRICE = ['open', 'high', 'low', 'close']
COLS = ['date', *PRICE, 'volume']
SYMS = ['CB', 'CSC', 'ZO']


def stats(df):
    return dict(rows=len(df), start=str(df.date.min().date()), end=str(df.date.max().date()),
                duplicate_dates=int(df.date.duplicated().sum()),
                nonpositive_prices=int((df[PRICE] <= 0).sum().sum()),
                nonfinite_prices=int((~np.isfinite(df[PRICE])).sum().sum()),
                warmup_bars_before_2023_11_20=int((df.date < pd.Timestamp('2023-11-20')).sum()))


def build(base: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    description = json.loads((base/'dataset_description.json').read_text(encoding='utf-8'))
    index = pd.read_csv(base/'inventory/databento_dataset_index.csv').set_index('databento_root')
    bars = pd.read_csv(base/'data/dated_contracts/eligible_dated_contract_bars.csv.gz', low_memory=False)
    config = {r['symbol']: r['multiplier'] for r in json.loads(
        (Path(__file__).resolve().parents[1]/'config/universe_future.json').read_text())}
    report = {'symbols': {}, 'calendars': {}, 'warnings': [], 'method': 'backward_ratio',
              'roll_scan_calendar_days': 60, 'roll_days': 5,
              'assumptions': [
                  'UTC daily bars, not settlements; full bar and volume known only at next UTC boundary.',
                  'Same-date volume roll is an end-of-bar convention, not an executable same-day open signal.',
                  'Original 60-day scan and front volume > 0 guard retained.',
                  'Calendar gate uses observed product weekdays even if a contract bar is absent.',
                  'Chain uses dated outright definitions ordered by expiration; earliest observed specification per contract.',
                  'Only contracts with eligible bars are in the chain; missing held-contract bars remain gaps.',
                  'Chronological atomic transitions; incoming contract must not roll before it becomes held.',
                  'Backward factors use subsequent rolls and are ex-post research price levels, not tradable PnL.'
              ], 'source_caveats': description['caveats']}
    schedules, multipliers, outputs = [], [], {}
    for sym in SYMS:
        b = bars[bars.product_root.eq(sym)].copy()
        b['date'] = pd.to_datetime(b.bar_interval_start_utc, utc=True).dt.tz_localize(None).dt.normalize()
        weekend = b.date.dt.day_of_week.ge(5)
        weekend_rows, weekend_dates = int(weekend.sum()), int(b.loc[weekend, 'date'].nunique())
        b = b.loc[~weekend].copy()
        duplicates = int(b.duplicated(['raw_symbol', 'date']).sum())
        if duplicates:
            raise ValueError(f'{sym}: duplicate contract/date rows: {duplicates}')
        definitions = pd.read_csv(base/index.loc[sym, 'raw_definition_path'], low_memory=False)
        definitions = definitions[definitions.instrument_class.eq('F') & definitions.raw_symbol.isin(b.raw_symbol.unique())].copy()
        definitions['known'] = pd.to_datetime(definitions.ts_recv, utc=True)
        definitions['expiry'] = pd.to_datetime(definitions.expiration, utc=True).dt.tz_localize(None).dt.normalize()
        changed = definitions.groupby('raw_symbol').expiry.nunique()
        if (changed > 1).any():
            report['warnings'].append(f'{sym}: expiration revisions exist; earliest observed definitions used: {changed[changed > 1].to_dict()}')
        chain = definitions.sort_values('known').drop_duplicates('raw_symbol').sort_values(['expiry', 'raw_symbol'])
        qty = sorted(definitions.unit_of_measure_qty.dropna().unique().tolist())
        if len(qty) != 1:
            raise ValueError(f'{sym}: inconsistent contract quantities {qty}')
        quote_factor = .01 if description['native_quote_units'][sym].startswith('US cents/') else 1.
        point = qty[0]*quote_factor
        mismatch = point != config[sym]
        multipliers.append(dict(symbol=sym, native_quote_unit=description['native_quote_units'][sym],
            unit_of_measure='|'.join(sorted(definitions.unit_of_measure.dropna().unique())),
            definition_quantity=qty[0], usd_per_native_quote_unit=quote_factor,
            usd_per_1_quoted_price_unit_per_contract=point, configured_multiplier=config[sym],
            mismatch=mismatch, config_overstatement_factor=config[sym]/point,
            definition_source=index.loc[sym, 'raw_definition_path']))
        if mismatch:
            report['warnings'].append(f'{sym}: config multiplier {config[sym]} versus native-quote USD point value {point} ({config[sym]/point:g}x)')
        vault = {s: d.set_index('date').sort_index() for s, d in b.groupby('raw_symbol')}
        days = pd.DatetimeIndex(sorted(b.date.unique()))
        contracts = chain.raw_symbol.tolist()
        expiries = chain.expiry.tolist()
        events = []
        prior = days.min()
        for i in range(len(contracts)-2):
            old, new, nxt = contracts[i:i+3]
            expiry = expiries[i]
            if expiry < days.min():
                continue
            gate = expiry-pd.Timedelta(days=5)
            f, back = vault[old], vault[new]
            common = f.index.intersection(back.index)
            common = common[(common >= expiry-pd.Timedelta(days=60)) & (common <= expiry) & (common >= prior)]
            cross = [d for d in common if f.at[d, 'volume'] > 0 and back.at[d, 'volume'] > f.at[d, 'volume']]
            calendar = days[(days >= gate) & (days >= prior)]
            candidates = ([] if not cross else [(cross[0], 'volume')]) + ([] if calendar.empty else [(calendar[0], 'calendar')])
            if not candidates:
                break
            day, reason = min(candidates, key=lambda x: x[0])
            if day > days.max():
                break
            if cross and cross[0] == day and len(calendar) and calendar[0] == day:
                reason = 'calendar+volume'
            ev = dict(symbol=sym, roll_date=day, reason=reason, expiry=expiry)
            for label, a, z in [('front', old, new), ('back', new, nxt)]:
                common_close = vault[a].index.intersection(vault[z].index)
                common_close = common_close[common_close <= day]
                if common_close.empty:
                    raise ValueError(f'{sym} {label} {a}->{z} on {day}: no common close at/before roll')
                calibration = common_close.max()
                old_close, new_close = float(vault[a].at[calibration, 'close']), float(vault[z].at[calibration, 'close'])
                ratio = new_close/old_close
                ev[label+'_ratio'] = ratio
                schedules.append(dict(symbol=sym, series=label, roll_date=day, reason=reason,
                    old_contract=a, new_contract=z, ratio=ratio, calibration_date=calibration,
                    old_close=old_close, new_close=new_close, fallback_common_close=calibration != day,
                    expiry=expiry))
                if calibration != day:
                    report['warnings'].append(f'{sym} {label} {a}->{z}: roll {day.date()}, common close {calibration.date()}')
            ev.update(old=old, new=new, nxt=nxt)
            events.append(ev)
            prior = day
        if not events:
            raise ValueError(f'{sym}: no rolls')
        for label, suffix, initial in [('front', '', events[0]['old']), ('back', '2', events[0]['new'])]:
            held, start, segments = initial, days.min(), []
            for ev in events:
                d = vault[held].reset_index()
                segments.append(d[(d.date >= start) & (d.date < ev['roll_date'])].copy())
                held = ev['new'] if label == 'front' else ev['nxt']
                start = ev['roll_date']
            d = vault[held].reset_index()
            segments.append(d[d.date >= start].copy())
            raw = pd.concat(segments, ignore_index=True).sort_values('date').reset_index(drop=True)
            adjusted = raw[COLS].copy()
            factor = pd.Series(1., index=raw.index)
            for ev in events:
                factor.loc[raw.date < ev['roll_date']] *= ev[label+'_ratio']
            adjusted[PRICE] = adjusted[PRICE].mul(factor, axis=0).round(6)
            name = sym+suffix
            adjusted.to_csv(out/f'{name}.csv', index=False, date_format='%Y-%m-%d', float_format='%.6f')
            raw[COLS+['raw_symbol', 'instrument_id', 'bar_interval_end_utc', 'metadata_known_at']].to_csv(
                out/f'{name}_unadjusted.csv', index=False, date_format='%Y-%m-%d')
            s = stats(adjusted)
            s['has_200_warmup_bars'] = s['warmup_bars_before_2023_11_20'] >= 200
            assert s['duplicate_dates'] == s['nonpositive_prices'] == s['nonfinite_prices'] == 0
            assert (adjusted.high >= adjusted[PRICE].max(axis=1)).all()
            assert (adjusted.low <= adjusted[PRICE].min(axis=1)).all()
            s['missing_held_contract_dates'] = len(days.difference(pd.DatetimeIndex(raw.date)))
            s['rolls'] = len(events)
            if s['missing_held_contract_dates']:
                report['warnings'].append(f"{name}: {s['missing_held_contract_dates']} product weekdays lack held-contract bars; no fill applied")
            report['symbols'][name] = s
            outputs[name] = adjusted
        report['symbols'][sym]['input_weekend_rows_dropped'] = weekend_rows
        report['symbols'][sym]['input_weekend_dates_dropped'] = weekend_dates
        report['symbols'][sym]['input_duplicate_contract_dates'] = duplicates
    for a, z in [('CB', 'CSC'), ('CSC', 'ZO')]:
        joint = outputs[a][['date', 'close']].merge(outputs[z][['date', 'close']], on='date', suffixes=(f'_{a}', f'_{z}'), validate='one_to_one')
        joint.to_csv(out/f'calendar_{a}_{z}.csv', index=False, date_format='%Y-%m-%d')
        warmup = int((joint.date < pd.Timestamp('2023-11-20')).sum())
        report['calendars'][f'{a}_{z}'] = dict(rows=len(joint), start=str(joint.date.min().date()),
            end=str(joint.date.max().date()), warmup_bars_before_2023_11_20=warmup,
            has_200_warmup_bars=warmup >= 200, forward_fill=False)
        if warmup < 200:
            report['warnings'].append(f'{a}/{z}: only {warmup} common warmup bars; 200 required')
    schedule = pd.DataFrame(schedules)
    assert (schedule.calibration_date <= schedule.roll_date).all()
    schedule.to_csv(out/'roll_schedule.csv', index=False, date_format='%Y-%m-%d')
    pd.DataFrame(multipliers).to_csv(out/'multipliers.csv', index=False)
    report['checks'] = dict(no_calibration_after_roll=bool((schedule.calibration_date <= schedule.roll_date).all()),
        duplicate_roll_dates=int(schedule.duplicated(['symbol', 'series', 'roll_date']).sum()),
        positive_finite_ratios=bool((np.isfinite(schedule.ratio) & schedule.ratio.gt(0)).all()),
        all_series_have_200_warmup_bars=all(v['has_200_warmup_bars'] for v in report['symbols'].values()))
    report['roll_events_total'] = len(schedule)//2
    report['roll_calibrations_using_prior_common_close'] = int(schedule.fallback_common_close.sum())
    report['output_path'] = str(out)
    (out/'build_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, default=Path(r'C:\CU\IEOR 4511\pdf14_collection_work'))
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    build(args.base, args.output or args.base/'continuous_20261105')
