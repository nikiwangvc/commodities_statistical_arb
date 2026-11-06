"""Fixed gold-method RS/ZW experiment; native fills and CAD/USD accounting."""
import argparse
import importlib.metadata
import json
import logging
import os
from pathlib import Path

import numpy as np
import pandas as pd
from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.backtest.models import FeeModel
from nautilus_trader.config import BacktestEngineConfig, LoggingConfig
from nautilus_trader.model.currencies import CAD, USD
from nautilus_trader.model.enums import AccountType, OmsType, AssetClass, OrderStatus
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import FuturesContract
from nautilus_trader.model.objects import Money, Price, Quantity

from research.gc_gc2_report_replication.strategy import WFAStrategyConfig, completed_bars
from src.engine.data.loader import read_price_df, df_to_bars
from .prepare import ROOT, prepare, sha
from .strategy import RSZWStrategy

HERE=Path(__file__).resolve().parent


class ResearchFees(FeeModel):
    """Charge per-contract fees in instrument currency, with optional explicit cost scenario."""
    def __init__(self,strategy,slippage):
        super().__init__()
        self.strategy=strategy
        self.slippage=slippage

    def get_commission(self,order,fill_qty,fill_px,instrument):
        rate=self.strategy.rate() if instrument.quote_currency==CAD else 1.0
        amount=float(fill_qty)*(2/rate+self.slippage*float(fill_px)*float(instrument.multiplier))
        return Money(amount,instrument.quote_currency)


def instrument(symbol):
    return FuturesContract(instrument_id=InstrumentId(Symbol(symbol),Venue('SIM')),
        raw_symbol=Symbol(symbol),asset_class=AssetClass.COMMODITY,
        currency=CAD if symbol=='RS' else USD,price_precision=6,
        price_increment=Price.from_str('0.000001'),multiplier=Quantity.from_str('20' if symbol=='RS' else '50'),
        lot_size=Quantity.from_str('1'),underlying=symbol,activation_ns=0,
        expiration_ns=int(pd.Timestamp('2099-12-31',tz='UTC').value),ts_event=0,ts_init=0)


def reconstruct(out,config,slippage,final_native):
    native=out/'native'
    fills=pd.read_csv(native/'fill_events.csv')
    prices={s:pd.read_csv(out.parent/'inputs'/f'{s}.csv').set_index('date') for s in ('RS','ZW')}
    fx=pd.read_csv(out.parent/'inputs/fx_asof.csv').set_index('date')
    snapshots=pd.read_csv(native/'daily_native_equity.csv').set_index('date')
    balances={'RS':0.0,'ZW':config['initial_reference_capital_usd']}
    qty={'RS':0.0,'ZW':0.0};mult={'RS':20,'ZW':50}
    rows=[];trades=[];current=None;max_residual=0.0;fees_usd=0.0
    for date in prices['RS'].index:
        rate=float(fx.loc[date,'rate']);px={s:float(prices[s].loc[date,'close']) for s in qty}
        mark=lambda:balances['ZW']+qty['ZW']*px['ZW']*50+(balances['RS']+qty['RS']*px['RS']*20)*rate
        # Strategy's callback occurs before today's queued native fills.
        max_residual=max(max_residual,abs(mark()-float(snapshots.loc[date,'equity'])))
        day=fills.loc[fills.source_date.eq(date)] if len(fills) else fills
        if len(day) and not any(qty.values()):
            current={'entry_date':date,'local_start':balances.copy(),'fees_usd':0.0}
        for f in day.itertuples():
            s=f.symbol
            balances[s]-=f.signed_qty*f.price*mult[s]+f.fee_native
            qty[s]+=f.signed_qty
            fees_usd+=f.fee_usd
            if current:current['fees_usd']+=f.fee_usd
        if current and len(day) and not any(qty.values()):
            cad=balances['RS']-current['local_start']['RS'];usd=balances['ZW']-current['local_start']['ZW']
            trades.append({'entry_date':current['entry_date'],'exit_date':date,
                'holding_days':(pd.Timestamp(date)-pd.Timestamp(current['entry_date'])).days,
                'net_pnl_cad':cad,'net_pnl_usd_leg':usd,'net_pnl_usd_at_exit':usd+cad*rate,
                'fees_usd_at_fill':current['fees_usd']})
            current=None
        rows.append({'date':date,'equity':mark(),'cadusd':rate,'cad_equity':balances['RS']+qty['RS']*px['RS']*20,
            'usd_equity':balances['ZW']+qty['ZW']*px['ZW']*50,'qty_rs':qty['RS'],'qty_zw':qty['ZW'],
            'gross_notional_usd':abs(qty['RS'])*px['RS']*20*rate+abs(qty['ZW'])*px['ZW']*50,
            'rs_volume':prices['RS'].loc[date,'volume'],'zw_volume':prices['ZW'].loc[date,'volume']})
    equity=pd.DataFrame(rows).set_index('date').loc[config['evaluation_start']:]
    assert np.isfinite(equity.equity).all() and equity.equity.min()>0
    final_rate=float(equity.cadusd.iloc[-1]);last=equity.iloc[-1]
    assert abs(last.usd_equity-final_native[0])<0.1
    assert abs(last.cad_equity-final_native[1])<0.1
    assert max_residual<0.1, max_residual
    tr=pd.DataFrame(trades,columns=['entry_date','exit_date','holding_days','net_pnl_cad','net_pnl_usd_leg','net_pnl_usd_at_exit','fees_usd_at_fill'])
    equity.to_csv(out/'evaluation_equity.csv');tr.to_csv(out/'completed_spread_trades.csv',index=False)
    initial=config['initial_reference_capital_usd'];returns=equity.equity.pct_change();returns.iloc[0]=equity.equity.iloc[0]/initial-1
    dd=equity.equity/equity.equity.cummax().clip(lower=initial)-1
    timing=pd.read_csv(native/'timing_fills.csv') if len(fills) else pd.DataFrame()
    checks={'daily_native_ledger_reconciliation':True,'max_daily_residual_usd':max_residual,
        'native_final_cad_reconciled':True,'native_final_usd_reconciled':True,
        'fills_after_signal':bool((timing.fill_ns>timing.decision_ns).all()) if len(timing) else True,
        'synchronized_source_dates':bool((timing.gc_source_ns==timing.gc2_source_ns).all()) if len(timing) else True,
        'integer_quantities':bool((fills.signed_qty%1==0).all()),
        'no_forced_terminal_fill':not bool(timing.scheduled_terminal_liquidation.any()) if len(timing) else True}
    assert all(checks[k] for k in ('fills_after_signal','synchronized_source_dates','integer_quantities','no_forced_terminal_fill'))
    days=(pd.Timestamp(equity.index[-1])-pd.Timestamp(equity.index[0])).days
    total=last.equity/initial-1
    summary={'pair':'RS/ZW','status':'COMPLETED_CONTINUOUS_PRICE_RESEARCH',
        'total_return':total,'calendar_cagr':(1+total)**(365.25/days)-1,
        'max_drawdown':float(dd.min()),'sharpe':float(returns.mean()/returns.std(ddof=1)*np.sqrt(252)) if returns.std()>0 else 0,
        'completed_spread_trades':len(tr),'winning_trades':int((tr.net_pnl_usd_at_exit>0).sum()),
        'win_rate':float((tr.net_pnl_usd_at_exit>0).mean()) if len(tr) else None,
        'initial_equity_usd':initial,'final_equity_usd':float(last.equity),
        'final_native_usd_equity':final_native[0],'final_native_cad_equity':final_native[1],
        'fees_and_scenario_cost_usd_at_fill':fees_usd,'explicit_slippage_cost_rate':slippage,
        'open_qty_rs':qty['RS'],'open_qty_zw':qty['ZW'],
        'max_daily_gross_leverage':float((equity.gross_notional_usd/equity.equity).max()),
        'evaluation_start':equity.index[0],'evaluation_end':equity.index[-1],
        'evaluation_observations':len(equity),
        'post_exit_cad_translation_and_open_pnl_usd':float(last.equity-initial-tr.net_pnl_usd_at_exit.sum())}
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    (out/'verification.json').write_text(json.dumps(checks,indent=2)+'\n')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,1,figsize=(10,6),sharex=True)
    axes[0].plot(pd.to_datetime(equity.index),equity.equity/initial);axes[0].set_ylabel('NAV / initial')
    axes[0].set_title(f'RS/ZW native CAD/USD; cost scenario {slippage:.3%} — synthetic continuous prices')
    axes[1].plot(pd.to_datetime(equity.index),dd*100);axes[1].set_ylabel('Drawdown %')
    fig.tight_layout();fig.savefig(out/'equity_drawdown.png',dpi=160);plt.close(fig)
    return summary


def run(out,config,slippage):
    native=out/'native';native.mkdir(parents=True)
    fx=pd.read_csv(out.parent/'inputs/fx_asof.csv').set_index('date')
    params=json.loads((ROOT/'src/config/backtest_params_future.json').read_text())
    params.update(config['parameter_overrides'])
    kwargs={k:params[k] for k in ('in_sample','out_of_sample','entry_z','exit_z','stop_loss_z','risk_pct',
        'johansen_filter','johansen_cv','max_holding_period_days','halflife_filter_enabled','rolling_window_days','max_halflife_days')}
    cfg=WFAStrategyConfig(instrument_id_a='RS.SIM',instrument_id_b='ZW.SIM',mult_a=20,mult_b=50,
        initial_cash=config['initial_reference_capital_usd'],integer_qty=True,**kwargs)
    if config.get('entry_rule') == 'outside_threshold_reverting':
        from .entry_strategy import EntryOnlyStrategy
        strategy=EntryOnlyStrategy(cfg,fx)
    else:
        strategy=RSZWStrategy(cfg,fx)
    engine=BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(log_level='ERROR')))
    engine.add_venue(venue=Venue('SIM'),oms_type=OmsType.NETTING,account_type=AccountType.MARGIN,
        base_currency=None,starting_balances=[Money(config['initial_reference_capital_usd'],USD),Money(0,CAD)],
        fee_model=ResearchFees(strategy,slippage))
    for symbol in ('RS','ZW'):
        engine.add_instrument(instrument(symbol))
        frame=read_price_df(str(out.parent/'inputs'),symbol)
        engine.add_data(completed_bars(df_to_bars(frame,symbol,size_prec=0,futures=True)))
    engine.add_strategy(strategy);engine.run()
    final=strategy.native_nav()
    strategy.export_timing_audit(native)
    for name,report in [('nt_fills',engine.trader.generate_order_fills_report()),
        ('nt_positions',engine.trader.generate_positions_report()),
        ('nt_account',engine.trader.generate_account_report(Venue('SIM')))]:
        report.to_csv(native/f'{name}.csv')
    orders=engine.cache.orders()
    unfilled=[str(o) for o in orders if o.status != OrderStatus.FILLED]
    assert not unfilled,unfilled
    (out/'params_used.json').write_text(json.dumps(params,indent=2)+'\n')
    result=reconstruct(out,config,slippage,final)
    engine.dispose()
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'data/future/backtest/rs_zw_gold_method_20261106')
    parser.add_argument('--config',type=Path,default=HERE/'config.json')
    args=parser.parse_args();out=args.output
    out.mkdir(parents=True,exist_ok=False)
    os.environ['MPLCONFIGDIR']=str(out/'matplotlib_cache')
    config=json.loads(args.config.read_text())
    config['cost_scenarios']=[0.0,0.003]
    (out/'config_used.json').write_text(json.dumps(config,indent=2)+'\n')
    manifest={'status':'STARTED','runs':0,'parameter_search':False,
        'source_commit':__import__('subprocess').check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
        'research_hashes':{p.name:sha(p) for p in HERE.glob('*') if p.is_file()},
        'source_code_hashes':{str(p.relative_to(ROOT)):sha(p) for p in (ROOT/'src').rglob('*') if p.is_file() and p.suffix in ('.py','.json')}}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    (out/'requirements-installed.txt').write_text('\n'.join(sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions()))+'\n')
    prepare(out,config)
    summary=[]
    for name,cost in [('gold_cost_baseline',0.0),('explicit_30bp_cost',0.003)]:
        summary.append({'scenario':name,**run(out/name,config,cost)})
        manifest['runs']+=1
    assert manifest['source_code_hashes']=={str(p.relative_to(ROOT)):sha(p) for p in (ROOT/'src').rglob('*') if p.is_file() and p.suffix in ('.py','.json')}
    manifest['status']='COMPLETED';manifest['original_src_unchanged']=True
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    pd.DataFrame(summary).to_csv(out/'comparison.csv',index=False)
    print(json.dumps(summary,indent=2))


if __name__=='__main__':
    main()
