#!/usr/bin/env python
"""R3 fixed-schedule roll sensitivity. Native decisions delegated unchanged.

Run with conda run -n statarb python scripts/run_roll_v2.py --help.
All real PnL is daily variation margin on a single held dated contract;
roll transactions reset the mark and never book the old/new price gap.
"""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import importlib.metadata
import json
import logging
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import replicate_pairs as native

VARIANTS = ('v1_control', 'variant_1_causal_forward_index', 'variant_2_delayed_volume_roll')
AUDIT = []


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1048576), b''):
            h.update(b)
    return h.hexdigest()


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True).strip()


def clean(x):
    if isinstance(x, dict):
        return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [clean(v) for v in x]
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (float, np.floating)):
        return float(x) if math.isfinite(x) else None
    return x


def write(path, obj):
    Path(path).write_text(json.dumps(clean(obj), indent=2, allow_nan=False), encoding='utf-8')


class ObservedStrategy(native.ReplicationStrategy):
    """Read-only observation hooks: call the complete native method once."""
    def _process_wfa_bar(self, a, b, date):
        before = len(AUDIT)
        super()._process_wfa_bar(a, b, date)
        if len(AUDIT) == before:
            AUDIT.append(dict(date=str(date), native_ts=self._cur_ts,
                              bar=len(self._prices_a), outcome='warmup_or_no_beta',
                              beta=self._is_beta, z=None))

    def _execute_signal(self, z, a, b, nav, date):
        prev, held = self._prev_z, bool(self._tranches)
        cooling = self._cooling_off
        n = len(self.rec_signals)
        candidate = ('short' if prev > self.config.entry_z and z < self.config.entry_z else
                     'long' if prev < -self.config.entry_z and z >= -self.config.entry_z else '')
        super()._execute_signal(z, a, b, nav, date)
        actions = self.rec_signals[n:]
        # Diagnose the first applicable native guard after exits/cooldown.
        if actions:
            outcome = '+'.join(str(x['action']) for x in actions)
        elif cooling and self._cooling_off:
            outcome = 'cooldown'
        elif not self._johansen_ok:
            outcome = 'johansen_reject'
        elif self.config.halflife_filter_enabled and self._has_sufficient_data_for_halflife and not self._halflife_is_mean_reverting:
            outcome = 'halflife_not_reverting'
        elif self.config.halflife_filter_enabled and self._current_halflife is not None and self._current_halflife >= self.config.max_halflife_days > 0:
            outcome = 'halflife_too_slow'
        elif held:
            outcome = 'holding'
        elif abs(z) > self.config.stop_loss_z:
            outcome = 'outside_stop'
        elif candidate and abs(z) <= self.config.exit_z:
            outcome = 'crossover_past_exit'
        elif candidate:
            outcome = 'size_or_cap_reject'
        else:
            outcome = 'no_crossover'
        AUDIT.append(dict(date=str(date), native_ts=self._cur_ts, bar=len(self._prices_a),
                          beta=self._is_beta, mu=self._is_mu, sigma=self._is_sigma,
                          johansen_ok=self._johansen_ok, z=z, prev_z=prev, candidate=candidate,
                          outcome=outcome, in_position_before=held, nav=nav,
                          halflife=self._current_halflife,
                          qty_a=self._net_qty_a, qty_b=self._net_qty_b,
                          max_volume_participation=self.config.max_volume_participation,
                          volume_cap_called=False))


def mapping(vdir, product):
    """Use R2 supplied maps verbatim; derive control from actual schedule dates."""
    df = pd.read_csv(vdir / f'{product}_unadjusted.csv')
    if 'pre_close_contract' not in df:
        rolls = pd.read_csv(vdir / 'roll_schedule.csv')
        rolls = rolls[(rolls.symbol == product) & (rolls.series == 'front')]
        changes = {r.roll_date: r for r in rolls.itertuples()}
        held = rolls.sort_values('roll_date').iloc[0].old_contract
        pre, after, switch = [], [], []
        for r in df.itertuples():
            pre.append(held)
            if r.date in changes:
                assert changes[r.date].old_contract == held
                held = changes[r.date].new_contract
            after.append(held)
            switch.append(pre[-1] != held)
            assert r.raw_symbol == held, (product, r.date, r.raw_symbol, held)
        assert set(changes).issubset(set(df.date))
        df['pre_close_contract'], df['after_close_contract'] = pre, after
        df['return_contract'], df['switch_executed'] = pre, switch
    assert (df.return_contract == df.pre_close_contract).all()
    assert ((df.pre_close_contract != df.after_close_contract) == df.switch_executed).all()
    assert (df.pre_close_contract.iloc[1:].to_numpy() == df.after_close_contract.iloc[:-1].to_numpy()).all()
    return df.set_index('date')


def price_lookup(bars):
    assert not bars.duplicated(['product_root', 'raw_symbol', 'date']).any()
    return {(r.product_root, r.raw_symbol, r.date): float(r.close) for r in bars.itertuples()}


def ledger(fills, submissions, maps, px, pair, cfg, calendar, out):
    """Daily MTM, pre-existing exits, survivor rolls, after-close new entries.

    Process product dates independently, including non-paired roll dates. Metrics
    use native paired evaluation calendar; also export union-calendar equity.
    Partial native fills aggregate by submission/date/product, preserving qty/fee.
    """
    fee = float(cfg['params']['fee'])
    mult = dict(zip(pair['assets'], pair['multipliers']))
    events = []
    for (date, iid, side), g in fills.groupby(['source_date', 'instrument_id', 'side'], sort=False):
        s = submissions[(submissions.submitted_source_date == date) &
                        (submissions.instrument_id == iid) & (submissions.side == side)]
        assert len(s) == 1
        s = s.iloc[0]
        qty = float(g.last_qty.sum())
        assert abs(qty - s.qty) < 1e-9
        assert abs(g.commission.sum() - fee * qty) < 1e-9
        assert str(date) > str(s.signal_date)
        events.append(dict(date=date, product=iid.split('.')[0], qty=qty if side == 'BUY' else -qty,
                           reason=s.reason, source_signal_date=s.signal_date,
                           signal_native_ts=int(s.signal_ts), fill_native_ts=int(g.ts_event.iloc[0])))
    bydate = {}
    for e in events:
        bydate.setdefault(e['date'], []).append(e)
    positions, segments, transactions, marks, daily = {}, [], [], [], []
    equity = float(cfg['initial_cash'])
    trade_id = 0
    def close_price(p, c, d):
        val = px[(p, c, d)]
        assert math.isfinite(val) and val > 0
        return val
    def tx(d, p, c, q, reason, trade, source=None):
        row = dict(date=d, product=p, contract=c, signed_qty=q, price=close_price(p, c, d),
                   fee=abs(q)*fee, slippage=0.0, financing=0.0, reason=reason, trade=trade)
        if source:
            row.update({k: source[k] for k in ('source_signal_date', 'signal_native_ts', 'fill_native_ts')})
        transactions.append(row)
        return row['fee']
    def finish(p, d, reason):
        pos = positions[p]
        end = close_price(p, pos['contract'], d)
        gross = pos['qty'] * (end - pos['entry_price']) * mult[p]
        segments.append(dict(product=p, trade=pos['trade'], contract=pos['contract'], qty=pos['qty'],
                             entry_date=pos['entry_date'], exit_date=d,
                             entry_price=pos['entry_price'], exit_price=end,
                             gross_pnl=gross, fees=abs(pos['qty'])*fee*2,
                             net_pnl=gross-abs(pos['qty'])*fee*2, exit_reason=reason))
    dates = sorted(set().union(*(set(m.index) for m in maps.values())))
    dates = [d for d in dates if cfg['evaluation_start'] <= d <= cfg['evaluation_end']]
    for d in dates:
        gross, costs = 0.0, 0.0
        # Every overnight exposure marked in its OWN contract, including exit/roll day.
        for p, pos in list(positions.items()):
            if d not in maps[p].index:
                continue
            m = maps[p].loc[d]
            assert pos['contract'] == m.pre_close_contract, (p, d, pos, m.to_dict())
            price = close_price(p, pos['contract'], d)
            pnl = pos['qty'] * (price-pos['last']) * mult[p]
            marks.append(dict(date=d, product=p, contract=pos['contract'], trade=pos['trade'],
                              qty=pos['qty'], previous_mark=pos['last'], close=price,
                              gross_pnl=pnl, switch_executed=bool(m.switch_executed)))
            gross += pnl
            pos['last'] = price
        today = bydate.get(d, [])
        # Exit old contracts before any survivor roll.
        for e in today:
            if e['reason'] == 'entry':
                continue
            p = e['product']; pos = positions[p]
            assert abs(pos['qty'] + e['qty']) < 1e-9
            costs += tx(d, p, pos['contract'], e['qty'], 'exit', pos['trade'], e)
            finish(p, d, 'exit')
            del positions[p]
        for p, pos in list(positions.items()):
            if d in maps[p].index and maps[p].loc[d].switch_executed:
                new = maps[p].loc[d].after_close_contract
                costs += tx(d, p, pos['contract'], -pos['qty'], 'roll_close', pos['trade'])
                finish(p, d, 'roll_close')
                costs += tx(d, p, new, pos['qty'], 'roll_open', pos['trade'])
                pos.update(contract=new, entry_date=d, entry_price=close_price(p, new, d), last=close_price(p, new, d))
        if any(e['reason'] == 'entry' for e in today):
            assert not positions  # frozen single-tranche baseline, fail rather than improvise
            trade_id += 1
        for e in today:
            if e['reason'] != 'entry':
                continue
            p = e['product']; c = maps[p].loc[d].after_close_contract
            costs += tx(d, p, c, e['qty'], 'entry', trade_id, e)
            positions[p] = dict(qty=e['qty'], contract=c, entry_date=d,
                                entry_price=close_price(p,c,d), last=close_price(p,c,d), trade=trade_id)
        equity += gross-costs
        daily.append(dict(date=d, gross_pnl=gross, fees=costs, net_pnl=gross-costs, equity=equity))
    assert not positions, 'Open terminal positions require segment unrealized accounting'
    daily = pd.DataFrame(daily).set_index('date')
    seg, trans, mark = pd.DataFrame(segments), pd.DataFrame(transactions), pd.DataFrame(marks)
    gross, fees = float(mark.gross_pnl.sum()), float(trans.fee.sum())
    net = gross-fees
    residuals = dict(segment_gross_minus_daily=float(seg.gross_pnl.sum()-gross),
                     segment_fees_minus_transactions=float(seg.fees.sum()-fees),
                     daily_net_minus_gross_less_fees=float(daily.net_pnl.sum()-net),
                     equity_minus_net=float(equity-cfg['initial_cash']-net))
    assert max(abs(x) for x in residuals.values()) < 1e-7, residuals
    assert abs(trans[trans.reason.isin(['entry','exit'])].fee.sum()-fills.commission.sum()) < 1e-9
    series = daily.reindex(calendar).equity
    assert not series.isna().any()
    series.index = pd.to_datetime(series.index)
    metrics = native._metrics(series)
    metrics.update(gross_pnl=gross, commissions_usd=fees, net_pnl=net,
                   trade_fees_usd=float(fills.commission.sum()), roll_fees_usd=float(trans[trans.reason.str.startswith('roll')].fee.sum()),
                   roll_count=int((trans.reason == 'roll_open').sum()), spread_trades=trade_id,
                   slippage_usd=0.0, financing_usd=0.0, reconciliation=residuals,
                   final_equity=equity, metric_calendar='native paired evaluation dates',
                   native_fill_rows=len(fills), aggregated_native_leg_events=len(events))
    daily.to_csv(out/'actual_daily_union.csv')
    daily.reindex(calendar).to_csv(out/'actual_daily_paired.csv')
    seg.to_csv(out/'actual_segments.csv', index=False)
    trans.to_csv(out/'actual_transactions.csv', index=False)
    mark.to_csv(out/'actual_daily_marks.csv', index=False)
    legs = seg.groupby(['trade','product'], as_index=False)[['gross_pnl','fees','net_pnl']].sum()
    legs.to_csv(out/'actual_leg_reconciliation.csv', index=False)
    write(out/'actual_metrics.json', metrics)
    return metrics


def mapping_checks(maps, px):
    """Exercise Friday/holiday gaps, roll-date entry/exit, held-through rolls."""
    rows=[]
    for p,m in maps.items():
        dates=list(m.index)
        for i,d in enumerate(dates[:-1]):
            if not m.loc[d].switch_executed:
                continue
            old,new=m.loc[d,['pre_close_contract','after_close_contract']]
            nxt=dates[i+1]
            # Exit and entry at roll close have no overnight MTM on that close;
            # a survivor earns OLD's own move, then NEW's next own move.
            assert m.loc[nxt].pre_close_contract == new
            assert (p,old,d) in px and (p,new,d) in px
            assert (p,new,nxt) in px
            rows.append(dict(product=p, roll_date=d, next_product_date=nxt,
                             gap_days=(pd.Timestamp(nxt)-pd.Timestamp(d)).days,
                             exit_contract=old, entry_contract=new,
                             survivor_next_contract=new,
                             new_next_move=px[p,new,nxt]-px[p,new,d]))
    return pd.DataFrame(rows)


def synthetic_order_tests():
    """Actual ledger regression with weekend+holiday and all three roll orders."""
    dates=['2024-01-11','2024-01-12','2024-01-16','2024-01-17']
    m=pd.DataFrame(dict(pre_close_contract=['OLD','OLD','NEW','NEW'],
                        after_close_contract=['OLD','NEW','NEW','NEW'],
                        switch_executed=[False,True,False,False]), index=dates)
    prices={('X','OLD',d):v for d,v in zip(dates,[100,102,104,106])}
    prices.update({('X','NEW',d):v for d,v in zip(dates,[200,201,205,207])})
    return dates,m,prices


def checks(out):
    # Exercise production ledger, not a parallel formula implementation.
    dates,m,px=synthetic_order_tests()
    cfg=dict(initial_cash=10000, evaluation_start=dates[0], evaluation_end=dates[-1], params=dict(fee=2))
    results={}
    for name,entry,exit_,expected,rolls in [('survivor',dates[0],dates[-1],8,1),
                                           ('exit_on_roll',dates[0],dates[1],2,0),
                                           ('entry_on_roll',dates[1],dates[-1],6,0)]:
        f=pd.DataFrame([dict(source_date=entry,instrument_id='X.SIM',side='BUY',last_qty=1,commission=2,ts_event=1),
                        dict(source_date=exit_,instrument_id='X.SIM',side='SELL',last_qty=1,commission=2,ts_event=2)])
        s=pd.DataFrame([dict(submitted_source_date=entry,instrument_id='X.SIM',side='BUY',qty=1,reason='entry',signal_date='2024-01-10',signal_ts=0),
                        dict(submitted_source_date=exit_,instrument_id='X.SIM',side='SELL',qty=1,reason='exit',signal_date='2024-01-10',signal_ts=0)])
        dest=out/'checks'/name;dest.mkdir(parents=True,exist_ok=True)
        r=ledger(f,s,{'X':m},px,dict(assets=['X'],multipliers=[1]),cfg,dates,dest)
        assert r['gross_pnl']==expected and r['roll_count']==rolls
        assert r['commissions_usd']==4+4*rolls
        results[name]=r
    write(out/'ledger_regression_checks.json',results)


def compare(out, results, datasets, baseline):
    table, fits, decisions, volume, trades, fill_diffs = [], [], [], [], [], []
    controls=json.loads((baseline/'summary.json').read_text())['pairs']
    verification={}
    for p in ('CBCSC','CSCZO'):
        control=results['v1_control'][p]['native']
        keys=('total_return','max_drawdown','sharpe','completed_spread_trades','commissions_usd','final_equity')
        verification[p]={k:control[k]-controls[p][k] for k in keys}
        assert all(v==0 for v in verification[p].values()),verification
        # Daily control equity equality is stricter than summary comparison.
        c=pd.read_csv(out/'v1_control'/p/'daily_equity.csv')
        b=pd.read_csv(baseline/p/'daily_equity.csv')
        pd.testing.assert_frame_equal(c,b,check_exact=True)
        for v in VARIANTS:
            dest=out/v/p
            r=results[v][p]
            table.append(dict(pair=p,variant=v,basis='native_synthetic_index',
                              **{k:r['native'][k] for k in ('total_return','max_drawdown','sharpe','completed_spread_trades','commissions_usd')},
                              net_pnl=r['native']['final_equity']-r['native']['starting_equity']))
            table.append(dict(pair=p,variant=v,basis='actual_dated_contract_including_roll_fees',
                              **{k:r['actual'][k] for k in ('total_return','max_drawdown','sharpe','commissions_usd','net_pnl')},
                              completed_spread_trades=r['actual']['spread_trades']))
            if v=='v1_control':continue
            a=pd.read_csv(out/'v1_control'/p/'estimation_audit.csv')
            b=pd.read_csv(dest/'estimation_audit.csv')
            comp=a.merge(b,on='bar_number',suffixes=('_ctrl','_var'),validate='one_to_one')
            assert len(comp)==len(a)==len(b)
            comp['gate_changed']=comp.johansen_ok_ctrl != comp.johansen_ok_var
            comp['beta_diff']=comp.beta_var-comp.beta_ctrl
            comp['variant'],comp['pair']=v,p
            fits.extend(comp.to_dict('records'))
            a=pd.read_csv(out/'v1_control'/p/'decision_audit.csv').fillna('')
            b=pd.read_csv(dest/'decision_audit.csv').fillna('')
            comp=a.merge(b,on='date',suffixes=('_ctrl','_var'),validate='one_to_one')
            assert len(comp)==len(a)==len(b)
            comp['outcome_changed']=comp.outcome_ctrl != comp.outcome_var
            comp['candidate_changed']=comp.candidate_ctrl != comp.candidate_var
            comp['variant'],comp['pair']=v,p
            decisions.extend(comp.to_dict('records'))
            # Compare aggregated leg events; raw partial fills are not spread trades.
            a=pd.read_csv(out/'v1_control'/p/'submissions.csv')
            b=pd.read_csv(dest/'submissions.csv')
            comp=a.merge(b,on=['submitted_source_date','instrument_id','side','reason'],how='outer',suffixes=('_ctrl','_var'),indicator=True)
            comp['variant'],comp['pair']=v,p
            fill_diffs.extend(comp.to_dict('records'))
            # Chronological overlapping episodes, one row per spread round trip.
            def episodes(s):
                e=s[s.reason=='entry'].groupby('submitted_source_date').first().reset_index()
                x=s[s.reason!='entry'].groupby('submitted_source_date').first().reset_index()
                assert len(e)==len(x)
                return list(zip(e.submitted_source_date,x.submitted_source_date))
            ce,ve=episodes(a),episodes(b)
            used=set()
            for en,ex in ce:
                matching=[(i,ven,vex) for i,(ven,vex) in enumerate(ve) if i not in used and max(en,ven)<=min(ex,vex)]
                assert len(matching)<=1
                if matching:
                    i,ven,vex=matching[0];used.add(i)
                    trades.append(dict(pair=p,variant=v,status='overlapping_episode',control_entry=en,control_exit=ex,variant_entry=ven,variant_exit=vex,entry_changed=en!=ven,exit_changed=ex!=vex))
                else:trades.append(dict(pair=p,variant=v,status='removed_episode',control_entry=en,control_exit=ex))
            for i,(en,ex) in enumerate(ve):
                if i not in used:trades.append(dict(pair=p,variant=v,status='added_episode',variant_entry=en,variant_exit=ex))
    for v in VARIANTS[1:]:
        for p in ('CB','CSC','ZO'):
            a=datasets['v1_control'][p];b=datasets[v][p]
            comp=a[['volume']].join(b[['volume']],lsuffix='_ctrl',rsuffix='_var')
            comp=comp[comp.volume_ctrl!=comp.volume_var].copy()
            comp['product'],comp['variant']=p,v
            # Preserve exact source date; trace all pair decisions on changed-volume dates.
            for d,row in comp.iterrows():
                for pair in ('CBCSC','CSCZO'):
                    if p not in results[v][pair]['native']['assets']:continue
                    audit=pd.read_csv(out/v/pair/'decision_audit.csv')
                    found=audit[audit.date==d].to_dict('records')
                    volume.append(dict(date=d,product=p,variant=v,pair=pair,**row.to_dict(),decision=found,
                                       volume_cap_enabled=False,volume_read_by_sizing=False))
    pd.DataFrame(table).to_csv(out/'comparison_table.csv',index=False)
    pd.DataFrame(fits).to_csv(out/'full_window_comparison.csv',index=False)
    pd.DataFrame(decisions).to_csv(out/'full_decision_comparison.csv',index=False)
    pd.DataFrame(trades).to_csv(out/'spread_episode_comparison.csv',index=False)
    pd.DataFrame(fill_diffs).to_csv(out/'aggregated_leg_event_comparison.csv',index=False)
    write(out/'changed_volume_decisions.json',volume)
    write(out/'control_verification.json',verification)
    return table


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    for flag in ('config','variants-root','dated-bars','out-dir','baseline-dir'):
        ap.add_argument('--'+flag,required=True,type=Path)
    args=ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    out=args.out_dir.resolve();out.mkdir(parents=True,exist_ok=True)
    assert not (out/'master_summary.json').exists(), 'Choose a fresh versioned output directory'
    cfg=json.loads(args.config.read_text())
    assert cfg.get('ab_flags',{})=={} and cfg.get('fill_timing','d1')=='d1'
    hashes={str(p.resolve()):sha(p) for p in sorted(args.variants_root.rglob('*')) if p.is_file()}
    for p in (args.config,args.dated_bars,args.baseline_dir/'summary.json',ROOT/'scripts/replicate_pairs.py'):
        hashes[str(p.resolve())]=sha(p)
    code={str(p.relative_to(ROOT)):sha(p) for folder in ('src/engine','src/strategies') for p in (ROOT/folder).rglob('*.py')}
    manifest=dict(started_utc=dt.datetime.now(dt.timezone.utc).isoformat(),command=['conda','run','-n','statarb','python',*sys.argv],
                  cwd=str(ROOT),git_commit=git('rev-parse','HEAD'),git_dirty=bool(git('status','--porcelain')),
                  script_sha256=sha(__file__),input_hashes=hashes,code_hashes=code,configuration=cfg,
                  python=sys.version,dependencies={p:importlib.metadata.version(p) for p in ('numpy','pandas','scipy','statsmodels','nautilus_trader')},
                  r1_commit='4807b8462511bd706f36bbb80412f16cf78e378b',r2_commit='16542f8bb80b494fa7b079f9b2c84c66d86c9889',
                  native_reuse=False,observer='delegates each complete native method once; records state only')
    write(out/'manifest.json',manifest)
    bars=pd.read_csv(args.dated_bars)
    bars=bars[bars.product_root.isin(['CB','CSC','ZO'])].copy()
    bars['date']=pd.to_datetime(bars.ts_event).dt.strftime('%Y-%m-%d')
    px=price_lookup(bars)
    checks(out)
    results,datasets={},{}
    original=native.ReplicationStrategy
    native.ReplicationStrategy=ObservedStrategy
    try:
        for v in VARIANTS:
            vdir=args.variants_root/v
            datasets[v]={p:mapping(vdir,p) for p in ('CB','CSC','ZO')}
            vout=out/v;vout.mkdir(exist_ok=True)
            mapping_checks(datasets[v],px).to_csv(vout/'roll_calendar_checks.csv',index=False)
            for p,m in datasets[v].items():m.to_csv(vout/f'{p}_execution_map.csv')
            results[v]={}
            for pair in cfg['pairs']:
                dest=vout/pair['name'];AUDIT.clear()
                r=native.run_pair(pair,cfg,str(vdir),str(dest))
                pd.DataFrame(AUDIT).to_csv(dest/'decision_audit.csv',index=False)
                fills=pd.read_csv(dest/'fills.csv');subs=pd.read_csv(dest/'submissions.csv')
                eq=pd.read_csv(dest/'daily_equity.csv')
                actual=ledger(fills,subs,{p:datasets[v][p] for p in pair['assets']},px,pair,cfg,list(eq.date),dest)
                results[v][pair['name']]=dict(native=r['summary'],actual=actual,input_details=r['input_details'])
                print(v,pair['name'],json.dumps(clean(actual)),flush=True)
    finally:native.ReplicationStrategy=original
    table=compare(out,results,datasets,args.baseline_dir)
    # Inputs immutable throughout this run, including execution maps and schedules.
    assert all(sha(Path(p))==h for p,h in hashes.items())
    write(out/'master_summary.json',dict(results=results,comparison_table=table,finished_utc=dt.datetime.now(dt.timezone.utc).isoformat()))
    outputs={str(p.relative_to(out)):sha(p) for p in out.rglob('*') if p.is_file()}
    write(out/'output_hashes.json',outputs)
    return 0

if __name__=='__main__':
    raise SystemExit(main())
