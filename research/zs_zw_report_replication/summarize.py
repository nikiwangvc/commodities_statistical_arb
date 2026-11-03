"""Analyze saved native fills, accounts and positions; never simulate trading."""
import ast
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .__main__ import HERE, OUT, ROOT, protected_hashes, sha
from research.artifacts import verify_recorded

DAY_NS = 86_400_000_000_000


def read_csv(path):
    try:
        return pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def usd(value):
    if pd.isna(value):
        return 0.0
    return float(str(value).split()[0].replace("_", "").replace(",", ""))


def verify_preservation(manifest):
    # Post-run report-format corrections may change this analysis module only.
    # Keep the original run manifest and all execution/configuration hashes.
    name=str((HERE/"summarize.py").relative_to(ROOT))
    expected={k:v for k,v in manifest["protected_sha256"].items() if k!=name}
    verify_recorded(expected)


def main():
    manifest=json.loads((OUT/"manifest.json").read_text())
    config=json.loads((OUT/"config_used.json").read_text())
    params=json.loads((OUT/"params_used.json").read_text())
    assert manifest["completed"] and manifest["backtest_runs"] == 1
    verify_preservation(manifest)
    n=OUT/"native"
    positions=read_csv(n/"nt_positions.csv")
    fills=read_csv(n/"nt_fills.csv")
    decisions=read_csv(n/"timing_decisions.csv")
    signals=read_csv(n/"timing_signals.csv")
    events=read_csv(n/"timing_fills.csv")
    sizing=read_csv(n/"sizing_audit.csv")
    models=read_csv(n/"estimation_audit.csv")
    if (n/"timing_counts.json").exists():
        counts=json.loads((n/"timing_counts.json").read_text())
    else:
        saved=json.loads((OUT/"verification.json").read_text())
        counts={"terminal_fill_events":int(events.scheduled_terminal_liquidation.sum()) if not events.empty else 0,
                "unsubmitted_at_end":saved["unsubmitted_end_intents"]}
    account=read_csv(n/"nt_account.csv")
    account["time"]=pd.to_datetime(account.iloc[:,0],utc=True).dt.tz_localize(None)
    account=account.groupby("time",sort=True).last()
    account["total"]=pd.to_numeric(account.total)
    all_prices=pd.concat({s:pd.read_csv(OUT/"inputs"/(s+".csv"),parse_dates=["date"]).set_index("date").close
                          for s in config["assets"]},axis=1)
    prices=all_prices.loc[config["evaluation_start"]:config["evaluation_end"]]
    assert len(prices)==599 and len(all_prices)==798
    assert all_prices.notna().all().all() and (prices.index.dayofweek<5).all()
    if not positions.empty:
        positions["net_pnl"]=positions.realized_pnl.apply(usd)
        for c in ("ts_opened","ts_closed"):
            positions[c]=pd.to_datetime(positions[c],utc=True,errors="coerce").dt.tz_localize(None)
        closed=positions[positions.side=="FLAT"].copy()
        trades=closed.groupby(["ts_opened","ts_closed"]).agg(net_pnl=("net_pnl","sum"),legs=("net_pnl","size"))
        assert (trades.legs==2).all()
        open_positions=positions[positions.side!="FLAT"].copy()
    else:
        trades=pd.DataFrame(columns=["net_pnl","legs"])
        open_positions=positions.copy()
    trades.to_csv(OUT/"completed_spread_trades.csv")
    open_positions.to_csv(OUT/"open_positions_at_end.csv",index=False)
    fees=0.0
    if not fills.empty:
        assert (fills.status=="FILLED").all()
        fills["commission_usd"]=fills.commissions.apply(lambda s:sum(usd(v) for v in ast.literal_eval(s)))
        assert np.allclose(fills.commission_usd,fills.filled_qty*params["fee"],rtol=0,atol=.005)
        assert (fills.slippage==0).all()
        fees=float(fills.commission_usd.sum())
    for table in (decisions,signals,events):
        if table.empty: continue
        assert (table.a_source_ns==table.b_source_ns).all()
        assert (table.a_available_ns==table.a_source_ns+DAY_NS).all()
        assert (table.b_available_ns==table.b_source_ns+DAY_NS).all()
        assert (table.clock_ns>=table.a_available_ns).all()
        assert (table.clock_ns>=table.b_available_ns).all()
    next_observation=dict(zip(all_prices.index[:-1].asi8,all_prices.index[1:].asi8))
    if not events.empty:
        assert not events.scheduled_terminal_liquidation.any()
        assert (events.decision_ns<events.fill_ns).all()
        assert (events.decision_source_ns<events.a_source_ns).all()
        assert all(next_observation[int(r.decision_source_ns)]==int(r.a_source_ns) for r in events.itertuples())
        grouped=events.groupby("client_order_id").agg(quantity=("quantity","sum"),fill_ns=("fill_ns","last"))
        native_orders=fills.set_index("client_order_id").reindex(grouped.index)
        assert set(grouped.index)==set(fills.client_order_id)
        assert np.allclose(grouped.quantity,native_orders.filled_qty,rtol=0,atol=1e-8)
        assert np.array_equal(grouped.fill_ns,pd.to_datetime(native_orders.ts_last,utc=True).astype("int64"))
        event_prices=events.groupby("client_order_id").apply(
            lambda g:float((g.quantity*g.price).sum()/g.quantity.sum()),include_groups=False)
        assert np.allclose(event_prices,native_orders.avg_px.reindex(event_prices.index),rtol=0,atol=1e-8)
        sides=fills.set_index("client_order_id").side.to_dict()
        events["signed_qty"]=events.apply(lambda r:r.quantity*(1 if sides[r.client_order_id]=="BUY" else -1),axis=1)
        expected_close=np.where(events.instrument_id=="ZS.SIM",events.a_close,events.b_close)
        assert np.allclose(events.price,expected_close,rtol=0,atol=2.1e-6)
        assert abs(sum(events.commission.apply(usd))-fees)<.01
    marked=[]
    for day,price in prices.iterrows():
        clock=day+pd.Timedelta(days=1)
        cash=float(account.total.asof(clock))
        held=positions[(positions.ts_opened<=clock)&(positions.ts_closed.isna()|(positions.ts_closed>clock))] if not positions.empty else positions
        unrealized=gross=0.0
        for p in held.itertuples():
            symbol=p.instrument_id.split(".")[0]
            direction=1 if p.entry=="BUY" else -1
            unrealized+=direction*p.peak_qty*50*(price[symbol]-p.avg_px_open)
            gross+=p.peak_qty*50*price[symbol]
        nav=cash+unrealized
        marked.append(dict(date=day,available_at=clock,cash=cash,unrealized_pnl=unrealized,
                           equity=nav,gross_notional=gross,gross_leverage=gross/nav))
    marked=pd.DataFrame(marked).set_index("date")
    marked.to_csv(OUT/"evaluation_equity.csv")
    initial=config["initial_reference_capital"]
    final=float(marked.equity.iloc[-1])
    # Reconcile ONLY actual native fills. This is a post-run identity, not a
    # strategy runner or a fill model: net sale proceeds + remaining inventory.
    signed_fill_notional=0.0
    final_inventory=0.0
    if not events.empty:
        signed_fill_notional=float((events.signed_qty*events.price*50).sum())
        for iid,quantity in events.groupby("instrument_id").signed_qty.sum().items():
            symbol=iid.split(".")[0]
            final_inventory+=quantity*50*float(prices[symbol].iloc[-1])
            actual=open_positions.loc[open_positions.instrument_id==iid] if not open_positions.empty else open_positions
            native_quantity=sum((1 if p.side=="LONG" else -1)*p.quantity for p in actual.itertuples())
            assert np.isclose(quantity,native_quantity,rtol=0,atol=1e-8)
    fill_identity_equity=initial-signed_fill_notional-fees+final_inventory
    assert abs(final-fill_identity_equity)<.05,(final,fill_identity_equity)
    realized=float(positions.net_pnl.sum()) if not positions.empty else 0.0
    assert abs(float(account.total.iloc[-1])-initial-realized)<.05
    # Include the initial reference equity explicitly for first-day risk metrics.
    equity_with_initial=pd.concat([pd.Series([initial],index=[prices.index[0]-pd.Timedelta(days=1)]),marked.equity])
    returns=equity_with_initial.pct_change().dropna()
    sharpe=float(returns.mean()/returns.std(ddof=1)*np.sqrt(252)) if returns.std(ddof=1)>0 else None
    metrics=dict(total_return=final/initial-1,sharpe=sharpe,sharpe_annualization=252,risk_free_rate=0,
                 max_drawdown=float((equity_with_initial/equity_with_initial.cummax()-1).min()),
                 completed_spread_trades=len(trades),winning_trades=int((trades.net_pnl>0).sum()),
                 win_rate=float((trades.net_pnl>0).mean()) if len(trades) else None,
                 max_daily_gross_leverage=float(marked.gross_leverage.max()),
                 max_daily_gross_leverage_date=str(marked.gross_leverage.idxmax().date()),
                 commissions_usd=fees,explicit_slippage_usd=0.0,configured_slippage=params["slippage"],
                 configured_slippage_applied=False,financing_usd=0.0,starting_equity=initial,final_equity=final,
                 final_cash=float(account.total.iloc[-1]),final_unrealized_pnl=float(marked.unrealized_pnl.iloc[-1]),
                 open_native_positions_at_end=len(open_positions),evaluation_start=str(prices.index[0].date()),
                 evaluation_end=str(prices.index[-1].date()),evaluation_observations=len(prices),warmup_observations=199)
    sizing_checks=[]
    if not sizing.empty:
        orders=fills.set_index("client_order_id")
        for row in sizing.itertuples():
            assert row.multiplier_a==row.multiplier_b==50
            assert row.qty_a==round(row.expected_qty_a_unrounded) and row.qty_b==round(row.expected_qty_b_unrounded)
            assert np.isclose(row.notional_a,row.qty_a*row.price_a*50,rtol=1e-13)
            assert np.isclose(row.notional_b,row.qty_b*row.price_b*50,rtol=1e-13)
            assert row.order_id_a in orders.index and row.order_id_b in orders.index
            assert orders.loc[row.order_id_a,"filled_qty"]==row.qty_a
            assert orders.loc[row.order_id_b,"filled_qty"]==row.qty_b
            model=models.loc[pd.to_datetime(models.date)<=pd.Timestamp(row.signal_date)].iloc[-1]
            assert model.johansen_ok
            sizing_checks.append(dict(signal_date=row.signal_date,quantity_a=row.qty_a,quantity_b=row.qty_b,
                                      formula_verified=True,native_fills_match=True))
    pd.DataFrame(sizing_checks).to_csv(OUT/"sizing_verification.csv",index=False)
    planned=pd.read_csv(OUT/"planned_walk_forward.csv")
    checks=dict(backtest_runs=1,native_engine_only=True,original_code_data_and_prior_results_unchanged=True,
                paired_callbacks=len(decisions),signals=len(signals),native_fill_events=len(events),filled_orders=len(fills),
                total_contract_sides=int(fills.filled_qty.sum()) if not fills.empty else 0,
                all_fills_on_exact_next_paired_observation=True,stale_fills=0,terminal_fill_events=counts["terminal_fill_events"],
                unsubmitted_end_intents=counts["unsubmitted_at_end"],planned_windows=len(planned),
                full_50_observation_windows=int((planned.trading_observations==50).sum()),
                final_window_observations=int(planned.trading_observations.iloc[-1]),model_fits=len(models),
                johansen_passing_fits=int(models.johansen_ok.sum()),johansen_failing_fits=int((~models.johansen_ok).sum()),
                deferred_model_updates=int(((models.bar_number-200)%50!=0).sum()),entries_sizing_verified=len(sizing_checks),
                cap_binding_entries=int(sizing.cap_binding.sum()) if not sizing.empty else 0,
                formula_stop_risk_fraction_min=float(sizing.formula_stop_risk_fraction.min()) if not sizing.empty else None,
                formula_stop_risk_fraction_max=float(sizing.formula_stop_risk_fraction.max()) if not sizing.empty else None,
                actual_entry_z_risk_proxy_min=float(sizing.actual_entry_z_risk_proxy_fraction.min()) if not sizing.empty else None,
                actual_entry_z_risk_proxy_max=float(sizing.actual_entry_z_risk_proxy_fraction.max()) if not sizing.empty else None,
                fill_identity_equity=fill_identity_equity,fill_identity_residual_usd=final-fill_identity_equity,
                native_account_position_pnl_residual_usd=float(account.total.iloc[-1])-initial-realized,
                fee_per_contract_side=params["fee"],slippage_applied=False,financing_applied=False,
                analysis_code_sha256=sha(HERE/"summarize.py"),
                analysis_code_sha256_at_run=manifest["research_sha256"][str((HERE/"summarize.py").relative_to(ROOT))],
                post_run_analysis_correction="Read native order-report side column; no execution code or results changed")
    verify_preservation(manifest)
    (OUT/"summary.json").write_text(json.dumps(metrics,indent=2)+"\n")
    pd.DataFrame([metrics]).to_csv(OUT/"summary.csv",index=False)
    (OUT/"verification.json").write_text(json.dumps(checks,indent=2)+"\n")
    print(json.dumps(metrics,indent=2))
    print(json.dumps(checks,indent=2))


if __name__=="__main__":
    main()
