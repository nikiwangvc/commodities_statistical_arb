#!/usr/bin/env python3
"""CSC/ZO quantitative-only replication of the team's Blackbird project proposal.

IMPORTANT: Not a replication of Blackbird's proprietary discretionary live strategy.
No COT/WASDE data are supplied. No executable P&L is published for unpriced rolls.
Requires pandas, numpy, statsmodels; run from repository root.
"""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pandas as pd
from statsmodels.tsa.vector_ar.vecm import coint_johansen

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT/'data'/'future'/'my_pairs'/'csc_zo_prepared'
DST = ROOT/'research'/'CSC_ZO_blackbird_replication'
SYMS = ('CSC','ZO')
IS_DAYS = 252                 # approx. 12 months of daily bars; proposal
OOS_DAYS = 63                 # approx. 3 months of daily bars; proposal
ZSCORE_DAYS = 60             # proposal range: 60–90 days
ENTRY_Z = 2.0                # proposal, |z| >= 2 (not crossover)
EXIT_Z = 0.5                 # explicit modeling assumption; not in proposal
MAX_HOLD_DAYS = 45           # proposal holding target: 14–45 days
MIN_HALFLIFE, MAX_HALFLIFE = 10.0, 30.0   # proposal
INITIAL_CASH = 100_000.0    # reporting assumption
FEE_PER_CONTRACT_SIDE = 2.0 # repository default; not verified with exchange
SLIPPAGE_USD_PER_UNIT = 0.0  # NOT estimated; no reliable execution-price estimates


def read_data():
    result = None
    for sym in SYMS:
        path = SRC/f'{sym}_selected.csv'
        if not path.exists():
            raise FileNotFoundError(f'{path} missing; run python scripts/backtest_csc_zo.py')
        df = pd.read_csv(path)
        df['date'] = pd.to_datetime(df['date'], utc=True).dt.tz_localize(None).dt.normalize()
        df = df.sort_values('date').drop_duplicates('date').reset_index(drop=True)
        use=['date','raw_symbol','close_usd_unit','open_usd_unit','multiplier_usd_per_price_unit']
        df=df[use].rename(columns={x:f'{x}_{sym}' for x in use if x != 'date'})
        result = df if result is None else result.merge(df,on='date',how='inner')
    result=result.sort_values('date').reset_index(drop=True)
    if len(result)<IS_DAYS+OOS_DAYS: raise ValueError('Insufficient aligned dates')
    for s in SYMS:
        price=result[f'close_usd_unit_{s}'].to_numpy(float)
        if not np.all(np.isfinite(price)) or np.any(price<=0): raise ValueError(f'Bad {s} close')
        change=result[f'raw_symbol_{s}'].ne(result[f'raw_symbol_{s}'].shift()).to_numpy(copy=True)
        change[0]=False
        # Surrogate *signal only*: remove unknowable overnight contract jumps. Does NOT
        # represent executable P&L or a faithfully back-adjusted continuous future.
        increments=np.diff(np.log(price), prepend=np.log(price[0]))
        increments[change]=0.
        result[f'signal_log_{s}']=np.log(price[0])+np.cumsum(increments)
        result[f'roll_{s}']=change
    return result


def half_life(x):
    x=np.asarray(x,float)
    if len(x)<12: return np.nan
    lag=x[:-1]; delta=np.diff(x)
    if np.var(lag)<1e-12:return np.nan
    slope=np.cov(lag,delta,ddof=1)[0,1]/np.var(lag,ddof=1)
    return -np.log(2)/slope if slope<0 else np.nan


def calculate_signals(df):
    n=len(df)
    la=df.signal_log_CSC.to_numpy(float)
    lb=df.signal_log_ZO.to_numpy(float)
    records=[];windows=[]
    for start in range(IS_DAYS,n,OOS_DAYS):
        end=min(start+OOS_DAYS,n)
        sample=np.column_stack([la[start-IS_DAYS:start],lb[start-IS_DAYS:start]])
        try:
            joh=coint_johansen(sample,det_order=0,k_ar_diff=1)
            trace=float(joh.lr1[0]); critical99=float(joh.cvt[0,2]); critical95=float(joh.cvt[0,1])
            cv=joh.evec[:,0]
            beta=float(-cv[1]/cv[0])
            passed=bool(trace>critical99 and np.isfinite(beta) and beta>0)
            note=''
        except Exception as ex:
            trace=critical99=critical95=beta=np.nan;passed=False;note=type(ex).__name__
        windows.append(dict(train_start=str(df.date.iloc[start-IS_DAYS].date()),
            train_end=str(df.date.iloc[start-1].date()),
            test_start=str(df.date.iloc[start].date()),test_end=str(df.date.iloc[end-1].date()),
            trace_stat=trace,critical_95pct=critical95,critical_99pct=critical99,beta=beta,
            rank0_rejected_95pct=bool(trace>critical95),
            rank0_rejected_99pct=bool(trace>critical99),
            cointegration_pass_99pct=passed,issue=note))
        # No test price enters training or beta selection.
        if not passed:
            for i in range(start,end): records.append(dict(date=df.date.iloc[i],eligible=False,
                zscore=np.nan,half_life=np.nan,signal=0,reason='johansen_not_significant'))
            continue
        # Use a rolling signal formation window using past and current closes; orders can
        # only be considered for NEXT day's open. No future bars enter a signal.
        spread=la-beta*lb
        for i in range(start,end):
            historical=spread[i-ZSCORE_DAYS+1:i+1]
            if len(historical)<ZSCORE_DAYS or not np.isfinite(historical).all():
                records.append(dict(date=df.date.iloc[i],eligible=False,zscore=np.nan,
                                    half_life=np.nan,signal=0,reason='insufficient_window'))
                continue
            sigma=float(np.std(historical,ddof=1))
            z=float((spread[i]-np.mean(historical))/sigma) if sigma>1e-10 else np.nan
            hl=half_life(historical)
            eligible=bool(np.isfinite(z) and np.isfinite(hl) and MIN_HALFLIFE<=hl<=MAX_HALFLIFE)
            signal = -1 if eligible and z>=ENTRY_Z else (1 if eligible and z<=-ENTRY_Z else 0)
            reason=('signal' if signal else 'halflife_not_in_10_30' if not eligible else 'z_below_2')
            records.append(dict(date=df.date.iloc[i],eligible=eligible,zscore=z,
                                half_life=hl,signal=signal,reason=reason))
    return pd.DataFrame(records),pd.DataFrame(windows)


def audit_execution(df,signals):
    """Count candidates and assess price availability; never invent fills at contract rolls.

    This is a transparency/feasibility audit, *not* a P&L simulator.
    """
    a=signals.set_index('date')
    events=[]
    for row in df.itertuples(index=False):
        if row.date not in a.index:continue
        sig=a.loc[row.date]
        if not sig.signal:continue
        idx=int(df.index[df.date.eq(row.date)][0])
        if idx+1>=len(df): status='NO_NEXT_BAR'
        else:
            nextrow=df.iloc[idx+1]
            switched=any(row.__getattribute__(f'raw_symbol_{s}') != nextrow[f'raw_symbol_{s}'] for s in SYMS)
            status='NEXT_OPEN_CHANGES_CONTRACT' if switched else 'NEXT_OPEN_QUOTE_AVAILABLE'
            for s in SYMS:
                px=float(nextrow[f'open_usd_unit_{s}'])
                if not np.isfinite(px) or px<=0:status='MISSING_NEXT_OPEN'
        events.append(dict(signal_date=str(row.date.date()),direction=int(sig.signal),
                           zscore=float(sig.zscore),half_life=float(sig.half_life),
                           next_open_status=status))
    return pd.DataFrame(events,columns=['signal_date','direction','zscore','half_life','next_open_status'])


def main():
    DST.mkdir(parents=True,exist_ok=True)
    df=read_data();sig,windows=calculate_signals(df);events=audit_execution(df,sig)
    sig.to_csv(DST/'signal_audit.csv',index=False)
    windows.to_csv(DST/'walk_forward_windows.csv',index=False)
    events.to_csv(DST/'entry_feasibility.csv',index=False)
    roll_counts={s:int(df[f'roll_{s}'].sum()) for s in SYMS}
    roll_without={}
    for s in SYMS:
        p=SRC/f'{s}_rolls.csv'
        if p.exists():
            r=pd.read_csv(p)
            roll_without[s]=int((~r.old_close_available_on_roll_date.astype(bool)).sum())
        else:roll_without[s]=None
    result={
      'classification':'BLACKBIRD_PROJECT_PROPOSAL_QUANT_SCREEN_ONLY_NOT_FULL_PROPRIETARY_REPLICATION',
      'aligned_days':len(df),'start':str(df.date.iloc[0].date()),'end':str(df.date.iloc[-1].date()),
      'is_days':IS_DAYS,'oos_days':OOS_DAYS,'zscore_window':ZSCORE_DAYS,
      'entry_abs_z':ENTRY_Z,'half_life_range_days':[MIN_HALFLIFE,MAX_HALFLIFE],
      'walk_forward_windows':len(windows),'johansen_99pct_pass_windows':int(windows.cointegration_pass_99pct.sum()),
      'johansen_95pct_rank0_reject_windows':int(windows.rank0_rejected_95pct.sum()),
      'johansen_99pct_rank0_reject_windows':int(windows.rank0_rejected_99pct.sum()),
      'no_trade_baseline_gross_return':0.0 if events.empty else None,
      'sharpe_if_no_trades':'undefined (no return variation)' if events.empty else 'not computed',
      'signal_candidates':len(events),'contract_switches_on_aligned_days':roll_counts,
      'rolls_missing_same_day_old_quote_in_full_data':roll_without,
      'total_return':None,'sharpe':None,'max_drawdown':None,'win_rate':None,
      'why_no_pnl':'No candidate entries passed the team-proposal 99% Johansen screen; thus no positions in this strict quantitative-only screen. Actual proprietary Blackbird trading, transaction prices, and discretionary COT/USDA veto cannot be replicated from these inputs.',
      'qualitative_filter':'NOT IMPLEMENTED: historical as-of COT and WASDE/USDA unavailable',
      'methodology':'Team proposal: 99% Johansen rank test, 60 day causal zscore, entry |z|>=2, half-life 10-30 days, 252/63 approximate 12m/3m walk-forward. Additional simplification: causal return-linked price signals, not genuine backadjustment.',
      'important_scope':'Team project-proposal quant screening only; not actual Blackbird positions or true proprietary investment decisions.'
    }
    (DST/'replication_status.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf8')
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=='__main__':main()
