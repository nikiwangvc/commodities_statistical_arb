#!/usr/bin/env python3
"""Use existing repository NautilusTrader WFA strategy for CSC/ZO and CT/ZO.

Does not implement or override signals, Johansen settings or trading rules.
Only selects dated bars, converts units and invokes src.engine.backtest.single_lag.
It is a synthetic-continuous-futures diagnostic, NOT dated-contract executed P&L.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
import traceback
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'research' / 'blackbird_pairs_engine'
DATA = ROOT / 'data' / 'future' / 'my_pairs'
CFG = ROOT / 'src' / 'config' / 'backtest_params_future.json'
SYMBOLS = ('CSC', 'CT', 'ZO')
SCALE = {'CSC': 1.0, 'CT': 0.01, 'ZO': 0.01}
PAIRS = (('CSC', 'ZO'), ('CT', 'ZO'))


def checksum(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def raw_path(sym):
    primary = DATA / f'{sym}_dated.csv.gz'
    backup = BASE / 'input_raw' / f'{sym}_dated.csv.gz'
    if primary.is_file():
        return primary
    if backup.is_file():
        return backup
    raise FileNotFoundError(f'Missing {sym} data: {primary} or {backup}')


def pick_contracts(sym):
    """Existing CSC/ZO backtest_csc_zo.py selection rule, extended to CT.

    NOTE: CT input has no activation timestamps; expiry/volume/eligibility
    screen still applies but activation cannot be independently verified.
    """
    source = raw_path(sym)
    df = pd.read_csv(source)
    df['date'] = pd.to_datetime(df['ts_event'], utc=True).dt.normalize()
    df['expiry'] = pd.to_datetime(df['expiration'], utc=True)
    activated = pd.to_datetime(df['activation'], utc=True)
    delivery = pd.to_datetime(df['delivery_month'])
    months = (delivery.dt.year - df['date'].dt.year) * 12 + delivery.dt.month - df['date'].dt.month
    valid = (
        df['basic_research_eligible'].eq(True) &
        df[['open', 'high', 'low', 'close']].notna().all(axis=1) &
        df['volume'].gt(0) &
        (activated.le(df['date']) | (activated.isna() if sym == 'CT' else False)) &
        df['expiry'].gt(df['date'] + pd.Timedelta(days=7)) &
        months.between(0, 6)
    )
    eligible = df.loc[valid].sort_values(['date', 'expiry', 'raw_symbol'])
    chosen = []
    prev_sym = prev_exp = None
    for date, day in eligible.groupby('date', sort=True):
        held = day.loc[day['raw_symbol'].eq(prev_sym)] if prev_sym is not None else day.iloc[:0]
        if not held.empty:
            sel = held.iloc[0]
        else:
            eligible_fwd = day if prev_exp is None else day.loc[day['expiry'] > prev_exp]
            if eligible_fwd.empty:
                continue
            sel = eligible_fwd.iloc[0]
        chosen.append(sel)
        prev_sym, prev_exp = sel['raw_symbol'], sel['expiry']
    if not chosen:
        raise RuntimeError(f'No usable bars for {sym}')
    out = pd.DataFrame(chosen).sort_values('date').drop_duplicates('date', keep='last')
    out['roll'] = out['raw_symbol'].ne(out['raw_symbol'].shift())
    out.iloc[0, out.columns.get_loc('roll')] = False
    multiplier = out['unit_of_measure_qty'].astype(float).unique()
    if len(multiplier) != 1:
        raise RuntimeError(f'{sym} changing multipliers: {multiplier}')
    return out.set_index('date'), float(multiplier[0]), source


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--preflight-only', action='store_true')
    ap.add_argument('--initial-cash', type=float, default=1_000_000)
    args = ap.parse_args()
    cfg = json.loads(CFG.read_text())
    assert cfg['in_sample'] == 200 and cfg['out_of_sample'] == 50, 'Original config changed; inspect manually.'
    BASE.mkdir(parents=True, exist_ok=True)
    dataset = {s: pick_contracts(s) for s in SYMBOLS}
    master = {'original_engine': 'src.engine.backtest.single_lag.run_single_lag',
              'source_configuration': str(CFG.relative_to(ROOT)),
              'source_configuration_sha256': checksum(CFG),
              'unmodified_parameters': cfg,
              'original_engine_not_modified': True,
              'execution_warning': 'ORIGINAL ENGINE USES SYNTHETIC PER-SYMBOL FUTURES, NOT EXPIRY-SPECIFIC CONTRACTS. ENGINE PNL IS NOT VERIFIED REAL DATED-FUTURES PNL.',
              'pairs': {}}
    for a, b in PAIRS:
        name = f'{a}_{b}'
        folder = BASE / name
        inputs = folder / 'engine_inputs'
        inputs.mkdir(parents=True, exist_ok=True)
        aa, mult_a, path_a = dataset[a]
        bb, mult_b, path_b = dataset[b]
        dates = aa.index.intersection(bb.index)
        if len(dates) < cfg['in_sample'] + cfg['out_of_sample']:
            raise RuntimeError(f'{name} only has {len(dates)} aligned bars')
        aligned = {}
        roll_audit = pd.DataFrame({'date': dates.tz_localize(None)})
        for symbol, frame in [(a, aa), (b, bb)]:
            x = frame.loc[dates].copy()
            changed = x['raw_symbol'].ne(x['raw_symbol'].shift()).to_numpy(copy=True)
            changed[0] = False
            roll_audit[f'{symbol}_contract'] = x['raw_symbol'].to_numpy()
            roll_audit[f'{symbol}_contract_changed'] = changed
            raw = x[['open', 'high', 'low', 'close']].astype(float) * SCALE[symbol]
            raw.columns = ['Open', 'High', 'Low', 'Close']
            if not np.isfinite(raw.to_numpy()).all() or (raw.to_numpy() <= 0).any():
                raise ValueError(f'Bad prices {symbol} in {name}')
            raw['High'] = raw[['Open','High','Low','Close']].max(axis=1)
            raw['Low'] = raw[['Open','High','Low','Close']].min(axis=1)
            raw.index = raw.index.tz_localize(None)
            raw.index.name = 'Date'
            raw.to_csv(inputs / f'{symbol}.csv')
            aligned[symbol] = x
        roll_audit.to_csv(folder/'contract_changes.csv', index=False)
        pair_rec = {'aligned_days': len(dates), 'start': str(dates.min().date()),
                    'end': str(dates.max().date()), 'multipliers': [mult_a,mult_b],
                    'source_sha256': {a:checksum(path_a), b:checksum(path_b)},
                    'roll_counts': {s:int(roll_audit[f'{s}_contract_changed'].sum()) for s in (a,b)},
                    'status': 'preflight_only'}
        master['pairs'][name] = pair_rec
        print(f'{name}: {len(dates)} aligned bars, rolls {pair_rec["roll_counts"]}')
    (BASE/'manifest.json').write_text(json.dumps(master,indent=2,ensure_ascii=False)+'\n')
    if args.preflight_only:
        print('PREFLIGHT OK: no engine backtest run; no performance numbers claimed.')
        return
    try:
        sys.path.insert(0,str(ROOT))
        from src.engine.backtest.single_lag import run_single_lag
    except Exception as e:
        (BASE/'IMPORT_ERROR.txt').write_text(traceback.format_exc())
        raise RuntimeError('Cannot import repository ORIGINAL NautilusTrader engine. Install repository dependencies in Codespaces.') from e
    failures = []
    for a, b in PAIRS:
        name=f'{a}_{b}'
        folder=BASE/name
        info=master['pairs'][name]
        try:
            result = run_single_lag(
                lag_name=f'{name}_ORIGINAL_ENGINE', assets=[a,b],
                coint_vec=[1.0,-1.0], multipliers=info['multipliers'],
                params=cfg, prices_dir=str(folder/'engine_inputs'),
                output_dir=str(folder/'native_outputs'),
                initial_cash=args.initial_cash, integer_qty=True, log_price=False)
            if not result or result.get('equity') is None or result['equity'].empty:
                raise RuntimeError('Engine returned no equity observations')
            equity=result['equity'].dropna()
            metrics=result.get('metrics',{})
            summary={'status':'native_engine_completed', 'pair':name,
                     'diagnostic_only':True,
                     'not_executable_dated_contract_pnl':True,
                     'engine_equity_observations':len(equity),
                     'engine_end_vs_initial_cash':float(equity.iloc[-1]/args.initial_cash-1),
                     'engine_metrics':metrics,
                     'completed_trades_extracted':len(result.get('trades_df',[])),
                     'warning':master['execution_warning']}
            (folder/'native_summary.json').write_text(json.dumps(summary,indent=2,default=str)+'\n')
            info['status']='native_engine_completed_diagnostic_only'
            info['native_summary_path']=str((folder/'native_summary.json').relative_to(ROOT))
            print(f'{name} ORIGINAL engine completed: {len(equity)} equity observations; diagnostic only')
        except Exception as exc:
            info['status']='original_engine_failed'
            info['error']=str(exc)
            failures.append(name)
            (folder/'native_error.txt').write_text(traceback.format_exc())
            print(f'{name} FAILED: {exc}; see {folder}/native_error.txt',file=sys.stderr)
    (BASE/'manifest.json').write_text(json.dumps(master,indent=2,ensure_ascii=False)+'\n')
    if failures:
        raise SystemExit(f'Original engine failed for: {", ".join(failures)}. Do not report these pairs as reproduced.')
    print('Both pairs completed in the ORIGINAL engine. Roll-unsafe synthetic diagnostic ONLY.')


if __name__=='__main__':
    main()
