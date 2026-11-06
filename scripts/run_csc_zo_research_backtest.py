#!/usr/bin/env python3
"""CSC/ZO WFA research proxy. Not a verified executable futures backtest.

Run from any directory: python scripts/run_csc_zo_research_backtest.py
Inputs are the CSC/ZO dated Databento data supplied with the review bundle.
Output includes explicit roll/data-limit caveats. Uses no future bars for decisions.
"""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pandas as pd
from statsmodels.tsa.vector_ar.vecm import coint_johansen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/future/my_pairs'
OUT = DATA / 'csc_zo_research_results'
PARAM = ROOT / 'src/config/backtest_params_future.json'
INITIAL_CASH = 100_000.0
# Position notional cap is an ADDITIONAL safety assumption, not a repo setting.
MAX_GROSS_LEVERAGE = 2.0


def input_data():
    merged = None
    audit = {}
    for sym in ['CSC', 'ZO']:
        p = DATA / f'csc_zo_prepared/{sym}_selected.csv'
        a = pd.read_csv(p)
        a['date'] = pd.to_datetime(a['date'], utc=True).dt.tz_localize(None)
        a = a.sort_values('date').drop_duplicates('date')
        if sym == 'CSC':
            scale = 1.
        else:
            scale = 1.  # selected data already normalized to USD / unit
        keep = ['date', 'raw_symbol', 'open_usd_unit', 'close_usd_unit',
                'multiplier_usd_per_price_unit', 'roll']
        a = a[keep].rename(columns={c:f'{c}_{sym}' for c in keep if c!='date'})
        merged = a if merged is None else merged.merge(a, on='date', how='inner')
    merged = merged.sort_values('date').reset_index(drop=True)
    # Ensure correct roll flags AFTER date intersection (changes can occur on dropped days).
    for s in ('CSC','ZO'):
        merged[f'change_{s}'] = merged[f'raw_symbol_{s}'].ne(merged[f'raw_symbol_{s}'].shift())
        merged.loc[0, f'change_{s}'] = False
        # Causal synthetic log series: retain within-contract returns; zero unobserved
        # roll overnight return. This is NOT a tradable total-return series.
        price = merged[f'close_usd_unit_{s}'].astype(float).to_numpy()
        if np.any(price <= 0):
            raise ValueError(f'Nonpositive prices in {s}')
        ln = np.log(price)
        inc = np.zeros(len(price))
        inc[1:] = np.diff(ln)
        inc[merged[f'change_{s}'].to_numpy()] = 0.
        merged[f'causal_log_{s}'] = ln[0] + np.cumsum(inc)
    return merged


def estimate(pa, pb):
    """Mimic repo's 200-bar in-sample Johansen beta + frozen residual moments."""
    x = np.column_stack((pa, pb))
    try:
        r = coint_johansen(x, det_order=0, k_ar_diff=1)
        cv = r.evec[:, 0]
        beta = abs(float(cv[1] / cv[0]))
        if not np.isfinite(beta) or beta <= 1e-8 or beta > 100:
            raise ValueError('invalid Johansen beta')
        method = 'Johansen'
    except Exception:
        beta = abs(float(np.cov(pa, pb)[0,1] / np.var(pb, ddof=1)))
        method = 'OLS fallback'
    spread = pa - beta*pb
    return beta, float(spread.mean()), float(spread.std(ddof=1)), method


def half_life(series):
    # Same AR(1) spread change regression concept as repository.
    y = np.diff(series)
    lag = series[:-1]
    if len(y) < 9 or np.var(lag) < 1e-15:
        return np.nan, False
    alpha = float(np.cov(y, lag)[0,1] / np.var(lag, ddof=1))
    if not np.isfinite(alpha) or alpha >= 0:
        return np.nan, False
    return float(-np.log(2) / alpha), True


def metrics(equity, trades, fee, roll_unsupported):
    eq = equity['equity'].to_numpy(dtype=float)
    dr = np.diff(eq) / eq[:-1]
    dr = dr[np.isfinite(dr)]
    sharpe = float(np.sqrt(252) * dr.mean() / dr.std(ddof=1)) if len(dr)>1 and dr.std(ddof=1)>0 else None
    maxdd = float((eq / np.maximum.accumulate(eq) - 1).min())
    start, end = equity.date.iloc[0], equity.date.iloc[-1]
    years = (end-start).days / 365.25
    total = float(eq[-1]/eq[0]-1)
    cagr = float((eq[-1]/eq[0])**(1/years)-1) if years>0 and eq[-1]>0 and eq[0]>0 else None
    t = pd.DataFrame(trades)
    completed = t[t.action=='exit'] if not t.empty else pd.DataFrame()
    return {
        'status':'INDICATIVE_PROXY_NOT_EXECUTABLE',
        'initial_cash_usd':INITIAL_CASH, 'final_equity_usd':float(eq[-1]),
        'total_return':total, 'annualized_return':cagr, 'sharpe_proxy':sharpe,
        'max_drawdown':maxdd, 'completed_trades':int(len(completed)),
        'win_rate':float((completed.trade_pnl_usd>0).mean()) if len(completed) else None,
        'total_modeled_execution_cost_usd':float(fee),
        'unverifiable_roll_executions':int(roll_unsupported),
        'notes':[
            'Research proxy only. Not replication of NautilusTrader fills.',
            'Signals are computed at close and placed at following available daily open.',
            'On contract transitions old contract is ASSUMED closed at its prior observed close; missing same-day old quotes make this unverifiable.',
            'Roll overnight PnL is set to zero; actual fills, overnight PnL and roll basis are unobserved.',
            'A 2x gross-notional cap is added as a safety scenario assumption.',
            'Fee modeled as USD 2 per contract plus 0.003 times traded notional per side; repository fee model may not exactly match this treatment.',
            'WFA Johansen IS beta is estimated on causally constructed prices, with 200 IS and 50 OOS observations.',
            'Trade execution, report metrics and price scaling should be independently verified against exchange contract specifications.'
        ]
    }


def simulate(df, cfg):
    n = len(df)
    is_n, oos = int(cfg['in_sample']), int(cfg['out_of_sample'])
    price = {s:df[f'close_usd_unit_{s}'].to_numpy(float) for s in ['CSC','ZO']}
    op = {s:df[f'open_usd_unit_{s}'].to_numpy(float) for s in ['CSC','ZO']}
    mult = {s:df[f'multiplier_usd_per_price_unit_{s}'].to_numpy(float) for s in ['CSC','ZO']}
    q = {'CSC':0,'ZO':0}
    cash = INITIAL_CASH
    prev_z = 0.
    beta = mu = sigma = None
    pending = None
    direction = 0
    entry_dt = None
    entry_cash = None
    cooling = 0
    fee_sum = 0.
    rolls_unpriced = 0
    records, events, windows = [], [], []
    sidefee = float(cfg['fee'])
    sliprate = float(cfg['slippage'])
    obs_a, obs_b = df.causal_log_CSC.to_numpy(float), df.causal_log_ZO.to_numpy(float)
    for i in range(n):
        d = df.date.iloc[i]
        changed = {s:bool(df.loc[i, f'change_{s}']) for s in ['CSC','ZO']}
        # At the first bar the system has no prior trading decision.
        if i>0:
            for s in ['CSC','ZO']:
                if q[s] and changed[s]:
                    # Synthetic rollover at stale previous close: no old close on current
                    # date in most cases; this is the explicit non-executable assumption.
                    rolls_unpriced += 1
                    units = abs(q[s])
                    old_fee = units*(sidefee + sliprate*price[s][i-1]*mult[s][i-1])
                    new_fee = units*(sidefee + sliprate*op[s][i]*mult[s][i])
                    cash -= old_fee+new_fee
                    fee_sum += old_fee+new_fee
                    events.append(dict(date=str(d.date()), action='roll_proxy', leg=s,
                         contracts=units, old_contract=df.loc[i-1,f'raw_symbol_{s}'],
                         new_contract=df.loc[i,f'raw_symbol_{s}'], transaction_cost=old_fee+new_fee,
                         trade_pnl_usd=np.nan))
                elif q[s]:
                    cash += q[s]*(op[s][i]-price[s][i-1])*mult[s][i]
        # At today's OPEN, execute yesterday's close-based decision.
        if pending is not None:
            action, sign, signal_z = pending
            if action=='exit' and direction:
                gross = 0.
                for s in ('CSC','ZO'):
                    if q[s]:
                        cost = abs(q[s])*(sidefee + sliprate*op[s][i]*mult[s][i])
                        cash -= cost; fee_sum += cost
                        gross += cost
                        q[s]=0
                pnl = cash-entry_cash
                events.append(dict(date=str(d.date()),action='exit',leg='pair', contracts=0,
                                   old_contract='',new_contract='',transaction_cost=gross,
                                   trade_pnl_usd=pnl))
                direction=0; entry_dt=None; entry_cash=None
            elif action=='entry' and not direction and beta is not None and sigma is not None and sigma>1e-10:
                notion = cash * float(cfg['risk_pct']) / max((float(cfg['stop_loss_z'])-float(cfg['entry_z']))*sigma,1e-9)
                na, nb = notion, notion*abs(beta)
                gross=na+nb
                if gross>MAX_GROSS_LEVERAGE*max(cash,1):
                    scale=(MAX_GROSS_LEVERAGE*max(cash,1))/gross
                    na*=scale; nb*=scale
                qa=int(np.floor(na/max(op['CSC'][i]*mult['CSC'][i],1e-9)))
                qb=int(np.floor(nb/max(op['ZO'][i]*mult['ZO'][i],1e-9)))
                if min(qa,qb)>=1:
                    q['CSC'],q['ZO']=sign*qa,-sign*qb
                    cost=sum(abs(q[s])*(sidefee+sliprate*op[s][i]*mult[s][i]) for s in ('CSC','ZO'))
                    cash-=cost; fee_sum+=cost
                    direction=sign; entry_dt=d; entry_cash=cash + cost
                    events.append(dict(date=str(d.date()),action='entry',leg='pair',contracts=f'{qa}/{qb}',old_contract='',new_contract='',transaction_cost=cost,trade_pnl_usd=np.nan))
            pending=None
        for s in ('CSC','ZO'):
            if q[s]: cash += q[s]*(price[s][i]-op[s][i])*mult[s][i]
        z=np.nan
        if i+1>=is_n:
            baridx=i+1-is_n
            if (baridx % oos==0 and direction==0) or beta is None:
                beta,mu,sigma,method=estimate(obs_a[i-is_n+1:i+1],obs_b[i-is_n+1:i+1])
                windows.append({'date':str(d.date()),'beta':beta,'sigma':sigma,'method':method})
            if beta is not None and sigma>1e-10:
                sp = obs_a[i]-beta*obs_b[i]
                z=(sp-mu)/sigma
                window=obs_a[max(0,i-int(cfg['rolling_window_days'])+1):i+1]-beta*obs_b[max(0,i-int(cfg['rolling_window_days'])+1):i+1]
                hl, mean_reverting=half_life(window)
                # schedule next-day OPEN decision; never fill on same close used for signal.
                if direction:
                    hold=(d-entry_dt).days if entry_dt is not None else 0
                    if abs(z)>float(cfg['stop_loss_z']) or hold>=int(cfg['max_holding_period_days']) or direction*z>=-float(cfg['exit_z']):
                        pending=('exit',0,z)
                        if abs(z)>float(cfg['stop_loss_z']): cooling=int(np.sign(z))
                elif cooling:
                    if z*cooling<=0: cooling=0
                elif not pending and mean_reverting and np.isfinite(hl) and hl<float(cfg['max_halflife_days']):
                    if prev_z>float(cfg['entry_z']) and z<float(cfg['entry_z']) and z>float(cfg['exit_z']):
                        pending=('entry',-1,z)
                    elif prev_z<-float(cfg['entry_z']) and z>=-float(cfg['entry_z']) and z<-float(cfg['exit_z']):
                        pending=('entry',1,z)
                prev_z=z
        records.append(dict(date=d, equity=cash, zscore=z, position_a=q['CSC'],position_b=q['ZO'],
                            contract_a=df.loc[i,'raw_symbol_CSC'],contract_b=df.loc[i,'raw_symbol_ZO'],
                            roll_any=bool(changed['CSC'] or changed['ZO'])))
    # Mark at final close; no future opening available. Force end-close as hypothetical settlement.
    if direction:
        cost=sum(abs(q[s])*(sidefee+sliprate*price[s][-1]*mult[s][-1]) for s in ('CSC','ZO'))
        cash-=cost;fee_sum+=cost
        events.append(dict(date=str(df.date.iloc[-1].date()),action='exit',leg='pair',contracts=0,
                          old_contract='',new_contract='',transaction_cost=cost,trade_pnl_usd=cash-entry_cash))
        records[-1]['equity']=cash
    eq=pd.DataFrame(records)
    return eq, events, windows, metrics(eq,events,fee_sum,rolls_unpriced)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    config=json.loads(PARAM.read_text())
    df=input_data()
    if len(df)<int(config['in_sample'])+int(config['out_of_sample']):
        raise RuntimeError('Too little aligned data')
    eq, events, windows, stat=simulate(df,config)
    eq.to_csv(OUT/'equity_curve_proxy.csv',index=False)
    pd.DataFrame(events).to_csv(OUT/'trade_events_proxy.csv',index=False)
    pd.DataFrame(windows).to_csv(OUT/'wfa_windows.csv',index=False)
    (OUT/'metrics_proxy.json').write_text(json.dumps(stat,indent=2,allow_nan=False))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.figure(figsize=(10,4.8))
    plt.plot(eq.date,eq.equity)
    plt.title('CSC/ZO — Indicative WFA Proxy (NOT executable PnL)')
    plt.ylabel('Hypothetical Equity (USD)');plt.grid(alpha=.2)
    plt.tight_layout();plt.savefig(OUT/'equity_curve_proxy.png',dpi=170);plt.close()
    readme=f'''# CSC/ZO research proxy (not a tradeable futures performance report)\n\nThis script uses original repository configuration from `src/config/backtest_params_future.json`.\nWFA training/test window: {config['in_sample']}/{config['out_of_sample']}; entry {config['entry_z']}, exit {config['exit_z']}, stop {config['stop_loss_z']}.\nSignals computed on a causal roll-neutral log index. Entries/exits execute at the following available daily open.\n\n**Critical qualification:** Source quote audit shows missing same-day old-contract quotes for 29/31 CSC rolls and 16/16 ZO rolls. The proxy assumes old contracts can be disposed of at their **last observed close** and assumes zero overnight PnL at roll switches, which cannot be verified as live executable. Results are conditional illustrations, NOT reliable realized returns, Sharpe or drawdown. It also does not implement the original NautilusTrader fill simulator exactly.\n\nAdditional choices: max gross notional {MAX_GROSS_LEVERAGE:.0f}x equity; daily OHLC next-open approximation; cost $2/contract/side plus 0.003 of notional/side as a scenario; integer quantities; Johansen re-estimated on each flat IS/OOS boundary with deferred update if in position. Half-life screened by 20-bar spread AR regression.\n\nTo finish a defensible native contract-level backtest, obtain both old and new same-day quotes (or actual dated trade/fill prices), model real contract-specific settlements, execution times, futures margin, roll fees, and check timestamp availability and rule parity.\n'''
    (OUT/'README_LIMITATIONS.md').write_text(readme)
    print(json.dumps(stat,indent=2))
    print('Saved to:',OUT)

if __name__=='__main__':main()
