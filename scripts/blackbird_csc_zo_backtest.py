#!/usr/bin/env python3
"""Executable, causally timed CSC/ZO *project-proposal* backtest.

99% Johansen is the project's specification; --confidence 95 is an explicitly
labelled sensitivity experiment, not the proposal's acceptance criterion.

Daily bars only. Signals use close(t); orders fill at next observed open(t+1).
Open-to-open realized P&L uses the *same individual contract* on both dates.
Position is closed at the opening of the last observed session preceding a
known selected-contract change to avoid inventing an old-contract roll quote.
This pre-roll policy assumes selected roll schedule is known one session ahead.
A real execution replay requires contract-specific bid/ask and exchange fills.
Historical as-of COT/WASDE veto unavailable; do not claim complete Blackbird.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
from statsmodels.tsa.vector_ar.vecm import coint_johansen
import blackbird_csc_zo_replication as source

INITIAL_EQUITY=100_000.0
FEE_PER_CONTRACT_SIDE=2.0
SLIPPAGE_PCT_NOTIONAL_PER_SIDE=0.0003  # assumed; sensitivity, not exchange quote
GROSS_EXPOSURE=1.0 # conservative assumed gross exposure; vol target not implemented


def form_signals(df, confidence):
    a=df.signal_log_CSC.to_numpy(float); b=df.signal_log_ZO.to_numpy(float)
    n=len(df); signals=[None]*n; audits=[]
    ci=2 if confidence==99 else 1
    for start in range(source.IS_DAYS,n,source.OOS_DAYS):
        end=min(start+source.OOS_DAYS,n)
        x=np.column_stack((a[start-source.IS_DAYS:start],b[start-source.IS_DAYS:start]))
        j=coint_johansen(x,det_order=0,k_ar_diff=1)
        trace=float(j.lr1[0]); threshold=float(j.cvt[0,ci]); v=j.evec[:,0]
        beta=float(-v[1]/v[0]) if abs(v[0])>1e-12 else np.nan
        passed=bool(trace>threshold and np.isfinite(beta) and beta>0)
        audits.append(dict(start_train=str(df.date.iloc[start-source.IS_DAYS].date()),
                           end_train=str(df.date.iloc[start-1].date()),
                           start_test=str(df.date.iloc[start].date()),
                           end_test=str(df.date.iloc[end-1].date()),
                           trace_stat=trace,critical_value=threshold,beta=beta,
                           cointegration_pass=passed))
        spread=a-beta*b if passed else None
        for i in range(start,end):
            record=dict(date=df.date.iloc[i],window=start,passed=passed,
                        beta=beta,zscore=np.nan,half_life=np.nan,signal=0,eligible=False)
            if passed:
                hist=spread[i-source.ZSCORE_DAYS+1:i+1]
                if len(hist)==source.ZSCORE_DAYS and np.isfinite(hist).all():
                    std=float(np.std(hist,ddof=1))
                    z=float((spread[i]-np.mean(hist))/std) if std>1e-10 else np.nan
                    hl=source.half_life(hist)
                    eligible=bool(np.isfinite(z) and np.isfinite(hl) and
                                  source.MIN_HALFLIFE<=hl<=source.MAX_HALFLIFE)
                    signal=(-1 if z>=source.ENTRY_Z else 1 if z<=-source.ENTRY_Z else 0) if eligible else 0
                    record.update(zscore=z,half_life=hl,eligible=eligible,signal=signal)
            signals[i]=record
    return signals,pd.DataFrame(audits)


def simulate(df, signals, confidence, dst):
    # Positions in *integer dated* contracts: quantity signs are CSC, ZO.
    cash=INITIAL_EQUITY; qty={'CSC':0,'ZO':0}; active=None; entry_equity=0.0
    entry_fee=0.0; entry_date=None; entry_index=None
    events=[]; trades=[]; equity_rows=[]; skipped=[]
    def current_equity(i):
        return cash
    def fill(i,new_qty,reason):
        nonlocal cash
        date=df.date.iloc[i]
        for s in ('CSC','ZO'):
            dq=int(new_qty[s]-qty[s]); px=float(df[f'open_usd_unit_{s}'].iloc[i]);
            mul=float(df[f'multiplier_usd_per_price_unit_{s}'].iloc[i]);
            cost=abs(dq)*FEE_PER_CONTRACT_SIDE + abs(dq)*px*mul*SLIPPAGE_PCT_NOTIONAL_PER_SIDE
            if dq:
                cash-=cost
                events.append(dict(date=str(date.date()),symbol=s,
                                   contract=df[f'raw_symbol_{s}'].iloc[i],
                                   quantity_change=dq,open_usd_unit=px,
                                   multiplier=mul,transaction_cost=cost,reason=reason))
            qty[s]=new_qty[s]
    for i in range(len(df)):
        # Mark position from the prior opening to this opening in the SAME contracts.
        if i>0 and any(qty.values()):
            for s in ('CSC','ZO'):
                if qty[s] and df[f'raw_symbol_{s}'].iloc[i]!=df[f'raw_symbol_{s}'].iloc[i-1]:
                    raise AssertionError('Unpriced contract switch with open position')
                diff=(float(df[f'open_usd_unit_{s}'].iloc[i])-
                      float(df[f'open_usd_unit_{s}'].iloc[i-1]))
                cash+=qty[s]*diff*float(df[f'multiplier_usd_per_price_unit_{s}'].iloc[i])
        previous=signals[i-1] if i>0 else None
        # At last pre-roll *open*, flatten; selected schedule known in advance.
        pre_roll=(i+1<len(df) and any(df[f'raw_symbol_{s}'].iloc[i]!=df[f'raw_symbol_{s}'].iloc[i+1] for s in ('CSC','ZO')))
        # Never execute a previous-day signal on a contract already switched.
        switched=(i>0 and any(df[f'raw_symbol_{s}'].iloc[i]!=df[f'raw_symbol_{s}'].iloc[i-1] for s in ('CSC','ZO')))
        was_open=active is not None
        if was_open:
            should_exit=(pre_roll or switched or previous is None or not previous['passed'] or
                         previous['window']!=active['window'] or
                         i-entry_index>=source.MAX_HOLD_DAYS or
                         (np.isfinite(previous['zscore']) and
                          abs(previous['zscore'])<=source.EXIT_Z) or
                         (previous['signal']!=0 and previous['signal']!=active['direction']))
            if should_exit:
                why=('PRE_ROLL' if pre_roll else 'WINDOW_OR_SIGNAL_EXIT')
                fill(i,{'CSC':0,'ZO':0},why)
                trades.append(dict(entry_date=entry_date,exit_date=str(df.date.iloc[i].date()),
                                   direction=active['direction'],entry_window=active['window'],
                                   net_pnl=cash-entry_equity,holding_bars=i-entry_index))
                active=None
        # Do not open new trades on the first bar, ahead of roll, or on a roll day.
        if active is None and previous is not None and previous['passed'] and previous['signal'] and not pre_roll and not switched:
            d=previous['signal']; beta=previous['beta'];
            notional=GROSS_EXPOSURE*max(cash,0)
            # log spread A-beta B: long spread = long A / short beta dollars B
            weight_a=1/(1+beta); weight_b=beta/(1+beta)
            prices={s:float(df[f'open_usd_unit_{s}'].iloc[i])*float(df[f'multiplier_usd_per_price_unit_{s}'].iloc[i]) for s in ('CSC','ZO')}
            na=int(np.floor(notional*weight_a/prices['CSC']))
            nb=int(np.floor(notional*weight_b/prices['ZO']))
            if na>0 and nb>0:
                entry_equity=cash;entry_date=str(df.date.iloc[i].date());entry_index=i
                fill(i,{'CSC':d*na,'ZO':-d*nb},'ENTRY_NEXT_OPEN')
                active=dict(direction=d,window=previous['window'])
            else:
                skipped.append(dict(date=str(df.date.iloc[i].date()),reason='integer_lots_insufficient',beta=beta))
        equity_rows.append(dict(date=str(df.date.iloc[i].date()),equity=cash,
                                CSC_contract=df.raw_symbol_CSC.iloc[i],ZO_contract=df.raw_symbol_ZO.iloc[i],
                                CSC_qty=qty['CSC'],ZO_qty=qty['ZO']))
    if active is not None:
        # Liquidation at last recorded open for reporting; label as forced.
        i=len(df)-1
        fill(i,{'CSC':0,'ZO':0},'END_OF_DATA')
        trades.append(dict(entry_date=entry_date,exit_date=str(df.date.iloc[i].date()),
                           direction=active['direction'],entry_window=active['window'],
                           net_pnl=cash-entry_equity,holding_bars=i-entry_index))
        equity_rows[-1]['equity']=cash
        equity_rows[-1]['CSC_qty']=0;equity_rows[-1]['ZO_qty']=0
    eq=pd.DataFrame(equity_rows);t=pd.DataFrame(trades,columns=['entry_date','exit_date','direction','entry_window','net_pnl','holding_bars'])
    e=pd.DataFrame(events,columns=['date','symbol','contract','quantity_change','open_usd_unit','multiplier','transaction_cost','reason'])
    t.to_csv(dst/'completed_trades.csv',index=False);e.to_csv(dst/'fills_assumed_next_open.csv',index=False)
    eq.to_csv(dst/'equity_curve.csv',index=False)
    pd.DataFrame(skipped,columns=['date','reason','beta']).to_csv(dst/'skipped_entries.csv',index=False)
    curve=eq.equity.to_numpy(float)
    drawdown=curve/np.maximum.accumulate(curve)-1
    daily=eq.equity.pct_change().fillna(0).to_numpy(float)
    sharpe=(float(np.mean(daily)/np.std(daily,ddof=1)*np.sqrt(252)) if np.std(daily,ddof=1)>1e-12 else None)
    summary=dict(scope='TEAM_PROJECT_PROPOSAL_QUANT_ONLY_NOT_BLACKBIRD_LIVE_TRADING',
                 confidence=confidence,initial_cash=INITIAL_EQUITY,
                 total_return=float(cash/INITIAL_EQUITY-1),
                 max_drawdown=float(np.min(drawdown)),
                 sharpe=sharpe,trades=int(len(t)),
                 win_rate=float((t.net_pnl>0).mean()) if len(t) else None,
                 cost_assumption='USD 2 per contract side plus 0.03% traded notional per side',
                 gross_exposure_assumption=GROSS_EXPOSURE,
                 execution='close(t) signal, next observed open(t+1) fills, integer dated-contract lots, pre-roll opening liquidation',
                 missing='as-of COT/USDA veto, actual bid/ask, intraday roll fills, full 5-10y data; 7.5% vol target not implemented',
                 caveat='If there are zero trades, zero return is a flat-cash baseline, not evidence of strategy profitability.')
    (dst/'backtest_metrics.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
    return summary

def main():
    p=argparse.ArgumentParser();p.add_argument('--confidence',type=int,choices=[99,95],default=99);args=p.parse_args()
    dst=source.DST/('backtest_99pct' if args.confidence==99 else 'sensitivity_95pct')
    dst.mkdir(parents=True,exist_ok=True)
    df=source.read_data();sig,audits=form_signals(df,args.confidence)
    audits.to_csv(dst/'walk_forward_windows.csv',index=False)
    pd.DataFrame([x for x in sig if x is not None]).to_csv(dst/'signal_audit.csv',index=False)
    summary=simulate(df,sig,args.confidence,dst)
    summary.update(aligned_days=len(df),windows=len(audits),passed_windows=int(audits.cointegration_pass.sum()),
                   qualified_entry_signals=int(sum(x['signal']!=0 for x in sig if x is not None)))
    (dst/'backtest_metrics.json').write_text(json.dumps(summary,indent=2),encoding='utf8')
    print(json.dumps(summary,indent=2))
    print(f'Outputs: {dst}')

if __name__=='__main__':main()
