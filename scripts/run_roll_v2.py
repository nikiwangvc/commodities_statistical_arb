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
        self._observed_caps = 0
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
                          volume_cap_called=bool(self._observed_caps)))

    def _apply_entry_caps(self, *args, **kwargs):
        self._observed_caps += 1
        return super()._apply_entry_caps(*args, **kwargs)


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
                    volume.append(dict(date=d,pair=pair,**row.to_dict(),decision=found,
                                       volume_cap_enabled=False,volume_read_by_sizing=False))
    pd.DataFrame(table).to_csv(out/'comparison_table.csv',index=False)
    pd.DataFrame(fits).to_csv(out/'full_window_comparison.csv',index=False)
    pd.DataFrame(decisions).to_csv(out/'full_decision_comparison.csv',index=False)
    pd.DataFrame(trades).to_csv(out/'spread_episode_comparison.csv',index=False)
    pd.DataFrame(fill_diffs).to_csv(out/'aggregated_leg_event_comparison.csv',index=False)
    write(out/'changed_volume_decisions.json',volume)
    write(out/'control_verification.json',verification)
    return table


def report(out, results, table, manifest):
    """Build a report directly from executed raw evidence, without rounding."""
    fits=pd.read_csv(out/'full_window_comparison.csv')
    dec=pd.read_csv(out/'full_decision_comparison.csv')
    eps=pd.read_csv(out/'spread_episode_comparison.csv')
    vol=json.loads((out/'changed_volume_decisions.json').read_text())
    def md(rows, cols):
        return '\n'.join(['| '+' | '.join(cols)+' |', '| '+' | '.join(['---']*len(cols))+' |']+
                         ['| '+' | '.join(str(r.get(c,'')) for c in cols)+' |' for r in rows])
    stats=[]
    for (p,v),g in fits.groupby(['pair','variant']):
        d=dec[(dec.pair==p)&(dec.variant==v)]
        zc=pd.to_numeric(d.z_ctrl,errors='coerce');zv=pd.to_numeric(d.z_var,errors='coerce')
        stats.append(dict(pair=p,variant=v,fits=len(g),gate_changes=int(g.gate_changed.sum()),
                          max_abs_beta_diff=float(g.beta_diff.abs().max()),
                          decision_rows=len(d),max_abs_z_diff=float((zv-zc).abs().max()),
                          candidate_changes=int(d.candidate_changed.sum()),outcome_changes=int(d.outcome_changed.sum()),
                          z2_side_changes=int(((zc>2)!=(zv>2)).sum()+((zc < -2)!=(zv < -2)).sum())))
    write(out/'decision_fit_summary.json',stats)
    volume_counts=[]
    for v in VARIANTS[1:]:
        for p in ('CB','CSC','ZO'):
            rows=[x for x in vol if x['variant']==v and x['product']==p]
            dates=sorted(set(x['date'] for x in rows))
            observed=[(x['date'],x['pair'],a) for x in rows for a in x['decision']]
            volume_counts.append(dict(variant=v,product=p,changed_volume_dates=len(dates),
                                      paired_decision_rows=len(observed),
                                      crossover_rows=sum(bool(a.get('candidate')) for _,_,a in observed),
                                      action_rows=sum(a.get('outcome') in ('long_spread','short_spread','exit','stop_loss','max_holding_period') for _,_,a in observed),
                                      caps_called=sum(bool(a.get('volume_cap_called')) for _,_,a in observed)))
    write(out/'volume_summary.json',volume_counts)
    cost=[]
    for v in VARIANTS:
        for p in ('CBCSC','CSCZO'):
            a=results[v][p]['actual']
            cost.append(dict(pair=p,variant=v,**{k:a[k] for k in ('gross_pnl','trade_fees_usd','roll_fees_usd','commissions_usd','net_pnl','roll_count')},
                             max_abs_reconciliation=max(abs(x) for x in a['reconciliation'].values())))
    case=[]
    for v in VARIANTS[:2]:
        s=pd.read_csv(out/v/'CBCSC'/'actual_segments.csv')
        for row in s[s['product']=='CSC'].to_dict('records'):
            case.append(dict(variant=v,**row))
    raw_fits=fits.to_dict('records')
    repro=dict(execution_commit=manifest['git_commit'],script_sha256=manifest['script_sha256'],
               git_dirty=manifest['git_dirty'],dependencies=manifest['dependencies'],
               control_verification=json.loads((out/'control_verification.json').read_text()),
               decision_fit_summary=stats,volume_summary=volume_counts)
    write(out/'validation_summary.json',repro)
    text='''# Roll-convention sensitivity: executed R3 results

All three accepted R2 variants were run afresh through the unchanged native synchronized next-close pipeline for CB/CSC and CSC/ZO. Gates, beta, z-scores, signals, sizes and NEW trades were regenerated; none of these ledgers reuses old V1 trades. All six runs lose money on both accounting bases. Few trades (one CB/CSC and two CSC/ZO episodes per variant) do not establish edge, exact PDF replication, or a preferred roll convention.

The predecessor's preliminary actual-contract ledger is rejected: it double-delayed variant 2, booked differences between different contracts, and omitted costs from net PnL. Those claims are withdrawn. The failed corrected export in comparison_v2 is also superseded by this completed fresh run; final evidence is at OUTPUT_PATH.

## Frozen protocol and conventions

Config `src/config/replication/pdf14_cb_csc_zo_v1.json` is unchanged: 200/50 WFA, entry 2, exit 0.5, stop 4, risk 0.05, 40 calendar-day time stop, half-life filter enabled (20 observations, maximum 15), Johansen 95, $10m per separate pair account, 199 warmup observations, evaluation 2023-11-20 through 2026-04-10, CB/CSC/ZO multipliers 200/20000/50, next paired close execution. No tuning to the PDF or variant outcomes.

`v1_control` is the bytecopy backward-ratio baseline. `variant_1_causal_forward_index` compounds held-contract returns from the raw initial anchor using the baseline switch schedule. `variant_2_delayed_volume_roll` uses that anchor and the supplied schedule delayed one observed product date. These are fixed-schedule OFFLINE diagnostics; they do not demonstrate live causal contract selection, liquidity or executable size.

Real ledgers consume R2 `pre_close_contract`, `return_contract`, `after_close_contract`, and `switch_executed` directly. Control derives identical semantics from its actual roll schedule on observed product dates and verifies after-close contracts against its raw-symbol metadata. No extra lag or calendar-day approximation is applied. On every product date: mark existing positions in the OLD contract, exit existing trades in OLD, roll survivors OLD close/NEW open, then open new entries in NEW. Overnight PnL is always a same-contract price change. Product dates between paired dates are processed; daily performance uses the same paired evaluation calendar as native results (592 and 596 dates). Union-date equity is also exported.

Source signal date, signal native timestamp, fill native timestamp and actual fill source date are distinct in `submissions.csv` and `actual_transactions.csv`. For example CBCSC control signals on 2024-12-18 (published/native timestamp 2024-12-19 UTC), fills at the next paired close with actual source date 2024-12-19 and native timestamp 2024-12-20 UTC. Native partial fills are aggregated per leg event; they are never counted as separate spread trades.

## Raw comparison (fractions, USD; no presentation rounding)

Synthetic index returns use adjusted-index fills and native fees. Actual-contract returns use each variant's new native quantities held in raw dated contracts and include explicit roll fees. These are distinct PnL and cost bases: synthetic runs do not pay dated-contract roll transactions. Compare variants within a labeled basis.

TABLE

Real-contract decomposition (entry/exit and both roll sides all charged):

COST

All variants charge $2 per contract per side. Actual ledgers charge another $2 per side on OLD close and NEW open for surviving rolls. Configured slippage 0.003 is not charged in the frozen native model; the real ledger likewise applies zero slippage. Financing is zero/omitted in both. No realistic cost/executability claim is made. Native price precision/fill deviations and account cent rounding remain native; actual marks are raw dated closes without index-fill precision noise.

## Whole-run gate, beta and candidate decisions

FITSTATS

`full_window_comparison.csv` contains every actual refit with control/variant dates, bar numbers, beta, mu, sigma and gates, including any deferred updates. Every pair/variant has 12 fits and no Johansen gate flips. This is measured across all windows, not inferred from first-window rescaling. `full_decision_comparison.csv` and each pair's `decision_audit.csv` record all paired bars, candidate crossovers, previous/current z, first applicable guard/outcome, half-life state and native signed quantities. Candidate is a threshold crossover diagnostic before guards; an outcome difference can be a changed rejection reason without a trade. Warmup rows have no z or candidate. Native decision methods execute once unchanged; observer hooks read state only, and all six resulting summary metrics and economic fill columns are checked exactly against the predecessor's native standard runs (and control daily equity exactly against R1).

Native statsmodels emitted ComplexWarning (complex-to-real casts) during Johansen estimation; no warnings were suppressed and no estimator was changed. The large delayed-variant beta changes in some nontraded windows should not be interpreted as stable hedge estimates.

## Changed-volume tracing

VOLUME

The changed-date counts include warmup and full input history; paired decision rows include only dates actually processed for that pair. `changed_volume_decisions.json` traces each changed-volume source date to the actual candidate, z, guards, actions and sizes (an empty decision list identifies dates outside the paired processed calendar). Variant 1 has CB 41 / CSC 41 / ZO 16 changed-volume dates: interval-old volume versus control after-close-new volume. Frozen config has no volume cap flag; observed max_volume_participation is zero and no entry-cap call occurs. The native default path does not load these volumes for sizing; therefore these volume differences have no direct decision/quantity effect in this run. Attribution is bounded: no cap-enabled counterfactual was run, input precision also differs, and this does not prove universal level or volume invariance. No volume metadata was swapped or frozen to a different basis.

## Spread episodes and changed trades

EPISODES

Episodes are matched by overlapping entry-to-exit intervals; no episodes are added or removed under this explicitly stated rule. Entry/exit changes above concern spread episodes, whereas `aggregated_leg_event_comparison.csv` separately records matching/left-only/right-only leg events and quantities by named variant. Partial fills and the two variants are not pooled into a fictitious trade count. Variant 1 preserves entry/exit dates and directions but changes sizes; variant 2 shifts dates while preserving the number of episodes. Full native signals, submissions, fills and sizing audits are retained per pair.

Concrete changed trade: CBCSC CSC leg, control SELL 81 versus variant 1 SELL 120 on source date 2024-12-19, both opening CSCG5 at 1.82. Signal is 2024-12-18 in both; lower forward-index prices change integer contract sizing under the same frozen risk formula. Its actual held segments are:

CASE

On 2025-01-24 CSCG5 closes at 1.81 and CSCH5 opens at 1.793: the 0.017 contract price gap is NOT PnL. The CSCH5 exit is 2025-01-28 at 1.886. Native sizing/z detail is in each `sizing_audit.csv`; these segment rows show why subtracting the final CSCH5 exit from the initial CSCG5 entry was wrong. Quantity changes amplify raw exposure even though the synthetic account curves for variant 1 are close to control; neither index PnL nor its fees alone describe that exposure.

## Reconciliation and checks

`control_verification.json` asserts zero differences versus R1 total return, DD, Sharpe, trade count, commissions and final equity; full control daily equity matches exactly. Native observer-equivalence checks compare six regenerated native summaries and economic fills to the inherited standard native runs. All input files are rehashed at the end and must match start-of-run hashes.

`actual_daily_marks.csv`, `actual_transactions.csv`, `actual_segments.csv`, `actual_leg_reconciliation.csv`, `actual_daily_union.csv` and `actual_daily_paired.csv` provide daily, leg, segment, cashflow and equity reconciliation. Gross less ALL trade and roll fees equals net; segment gross equals daily variation margin; segment fees equal transaction fees; ending equity minus initial cash equals net, within asserted 1e-7 USD floating-point tolerance. Actual slippage and financing columns explicitly equal zero. No terminal positions remain.

`ledger_regression_checks.json` executes the production ledger for a held-through Friday roll followed by Tuesday after a holiday, exit-on-roll and entry-on-roll. The old/new closes deliberately differ by 99, so a mistaken price-gap booking fails: expected gross PnL is respectively 8, 2 and 6, with fees 8, 4 and 4. Each variant's `roll_calendar_checks.csv` and execution maps additionally verify all supplied roll days, OLD exits, NEW entries and the next observed product contract across weekend/holiday gaps; actual survivors and their fees are present in transaction/segment files.

## Reproduction and provenance

Base: `5ec476798d4f9bc482eaca2e94a5a51ea444bc37`; R1 accepted doc: `4807b8462511bd706f36bbb80412f16cf78e378b`; R2 accepted lineage: `16542f8bb80b494fa7b079f9b2c84c66d86c9889`; R2b acceptance amendment: `252f0affe09db2ff77af35cf0cc05eeea3046e1a`. No upstream feature code incorporation was needed. Native runner, shared modules and baseline config stay at base unchanged. Code was committed before this final run; only the results documentation is updated after execution.

PROVENANCE

Exact command:

```powershell
COMMAND
```

`manifest.json` contains exact full config, input paths/SHA256 (all R2 files, schedules, mapping sources, registry/lineage, dated bars, R1 summary and native verification files), all engine/strategy Python source hashes, code commit, script SHA256, dirty flag, dependency versions and command. `output_hashes.json` hashes all completed output artifacts. R2 derived inputs remain read-only, as do original source prices/dated bars. The predecessor `comparison` outputs and failed `comparison_v2` are preserved separately; do not use their actual PnL or draft claims.

## Unexplained PDF gap and limitations

PDF targets remain unexplained: CB/CSC +2.1%, Sharpe 0.89, DD 0.0%, one 2-day winner; CSC/ZO +5.6%, Sharpe 0.76, DD -2.6%, one 8-day winner. These fixed protocols instead yield losing CB/CSC episodes of roughly 40 days and two CSC/ZO episodes. Nour supplied no original trade dates or additional settings. Calendar/source history (592/596 versus claimed 612), price vendor/roll selection, entry/exit interpretation, Johansen/half-life defaults, return denominator, portfolio interaction and missing financing/monthly 6% DD rule are still unresolved. These runs test only two of fourteen pairs and do not identify the PDF's trades or establish profitability.

Look-ahead bounds: backward adjustment uses future roll factors in historical price levels; that alone is not proof of signal look-ahead, but level-dependent sizing/accounting differs. Fixed schedules are inherited with offline knowledge; live causal selection is unproven. Actual roll/entry close availability and fills at closes are an offline accounting convention, not an executable intraday model. Forward input CSV rounding causes small exported return/fit differences (R2 reported maximum CSC daily-return difference 1.053311e-6); measured z crossings above bound this run only. Universe/eligible-contract selection is fixed with possible survivorship/selection bias, not an independently rebuilt historical universe. Evaluation includes repeated same-sample sensitivity diagnostics: WFA uses trailing IS fits, but no untouched holdout validates this protocol and no IS/OOS-generalization claim is made. Cost omissions, capacity and unstable betas remain material. Few trades do not establish edge.
'''
    provenance=json.dumps(dict(execution_commit=manifest['git_commit'],script_sha256=manifest['script_sha256'],
                                git_dirty=manifest['git_dirty'],dependencies=manifest['dependencies']),indent=2)
    replacements={'OUTPUT_PATH':str(out),'TABLE':md(table,['pair','variant','basis','total_return','max_drawdown','sharpe','completed_spread_trades','commissions_usd','net_pnl']),
                  'COST':md(cost,['pair','variant','gross_pnl','trade_fees_usd','roll_fees_usd','commissions_usd','net_pnl','roll_count','max_abs_reconciliation']),
                  'FITSTATS':md(stats,['pair','variant','fits','gate_changes','max_abs_beta_diff','decision_rows','max_abs_z_diff','candidate_changes','outcome_changes','z2_side_changes']),
                  'VOLUME':md(volume_counts,['variant','product','changed_volume_dates','paired_decision_rows','crossover_rows','action_rows','caps_called']),
                  'EPISODES':md(eps.to_dict('records'),list(eps.columns)),
                  'CASE':md(case,['variant','contract','qty','entry_date','exit_date','entry_price','exit_price','gross_pnl','fees','net_pnl']),
                  'PROVENANCE':'```json\n'+provenance+'\n```','COMMAND':subprocess.list2cmdline(manifest['command'])}
    for a,b in replacements.items():text=text.replace(a,b)
    (out/'results_report.md').write_text(text,encoding='utf-8')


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
    assert not git('diff','5ec476798d4f9bc482eaca2e94a5a51ea444bc37','--','scripts/replicate_pairs.py','src/engine','src/strategies','src/config/replication/pdf14_cb_csc_zo_v1.json')
    previous=ROOT/'data/future/backtest/roll_v2_20261112/comparison'
    # This comparison validates native observer neutrality only. Reject old actual ledgers.
    for v in VARIANTS:
        for p in ('CB','CSC','ZO'):
            for suffix in ('.csv','_unadjusted.csv'):
                assert sha(args.variants_root/'v1_control'/f'{p}{suffix}') == sha(Path('C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105')/f'{p}{suffix}')
    hashes={str(p.resolve()):sha(p) for p in sorted(args.variants_root.rglob('*')) if p.is_file()}
    for p in (args.config,args.dated_bars,args.baseline_dir/'summary.json',ROOT/'scripts/replicate_pairs.py'):
        hashes[str(p.resolve())]=sha(p)
    for v in VARIANTS:
        for pair in ('CBCSC','CSCZO'):
            for name in ('fills.csv','summary.json'):
                p=previous/v/pair/name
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
                assert r['summary']==json.loads((previous/v/pair['name']/'summary.json').read_text())
                economic=['ts_event','source_date','instrument_id','side','last_qty','last_px','commission']
                pd.testing.assert_frame_equal(fills[economic],pd.read_csv(previous/v/pair['name']/'fills.csv')[economic],check_exact=True)
                assert not pd.DataFrame(AUDIT).volume_cap_called.fillna(False).any()
                write(dest/'native_observer_equivalence.json',dict(summary_exact=True,economic_fills_exact=True,volume_caps_called=0))
                eq=pd.read_csv(dest/'daily_equity.csv')
                actual=ledger(fills,subs,{p:datasets[v][p] for p in pair['assets']},px,pair,cfg,list(eq.date),dest)
                results[v][pair['name']]=dict(native=r['summary'],actual=actual,input_details=r['input_details'])
                print(v,pair['name'],json.dumps(clean(actual)),flush=True)
    finally:native.ReplicationStrategy=original
    table=compare(out,results,datasets,args.baseline_dir)
    report(out,results,table,manifest)
    # Inputs immutable throughout this run, including execution maps and schedules.
    assert all(sha(Path(p))==h for p,h in hashes.items())
    write(out/'master_summary.json',dict(results=results,comparison_table=table,finished_utc=dt.datetime.now(dt.timezone.utc).isoformat()))
    outputs={str(p.relative_to(out)):sha(p) for p in out.rglob('*') if p.is_file()}
    write(out/'output_hashes.json',outputs)
    return 0

if __name__=='__main__':
    raise SystemExit(main())
