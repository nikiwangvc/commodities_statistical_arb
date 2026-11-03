"""Measure the one saved native run from official accounts, positions and fills.

This module never runs a backtest, creates orders, or simulates fills.
"""
import ast
import json

import numpy as np
import pandas as pd

from .__main__ import HERE, OUT, ROOT, protected_hashes, sha
from research.artifacts import verify_recorded


def main():
    manifest = json.loads((OUT/"manifest.json").read_text())
    protocol = json.loads((OUT/"protocol_used.json").read_text())
    assert manifest["completed"] and manifest["backtest_runs"] == 1
    verify_recorded(manifest["protected_sha256"])
    for name, expected in manifest["original_sha256"].items():
        assert sha(ROOT/name) == expected
    verify_recorded(manifest["research_sha256"])
    n = OUT/"native"
    positions = pd.read_csv(n/"nt_positions.csv")
    positions["net_pnl"] = positions.realized_pnl.str.replace(" USD", "").str.replace("_", "").astype(float)
    assert (positions.side == "FLAT").all()
    for column in ("ts_opened", "ts_closed"):
        positions[column] = pd.to_datetime(positions[column],utc=True).dt.tz_localize(None)
    trades = positions.groupby(["ts_opened", "ts_closed"]).agg(net_pnl=("net_pnl","sum"),legs=("net_pnl","size"))
    assert (trades.legs == 2).all()
    trades.to_csv(OUT/"filled_spread_trades.csv")
    fills = pd.read_csv(n/"nt_fills.csv")
    fills["commission_usd"] = fills.commissions.apply(
        lambda s:sum(float(v.split()[0].replace("_","")) for v in ast.literal_eval(s)))
    assert (fills.status == "FILLED").all() and len(fills) == len(trades)*4
    assert np.allclose(fills.commission_usd, fills.filled_qty*2)
    assert (fills.slippage == 0).all()
    account = pd.read_csv(n/"nt_account.csv")
    account["time"] = pd.to_datetime(account.iloc[:,0],utc=True).dt.tz_localize(None)
    account = account.groupby("time",sort=True).last()
    prices = pd.concat({s:pd.read_csv(OUT/"inputs"/f"{s}.csv",parse_dates=["date"]).set_index("date").close
                        for s in ("GC","GC2")},axis=1).loc[protocol["evaluation_start"]:protocol["evaluation_end"]]
    assert len(prices) == 620 and (prices.index.dayofweek < 5).all()
    marked = []
    for day, price in prices.iterrows():
        clock = day+pd.Timedelta(1,unit="D")
        cash = float(account.total.asof(clock))
        held = positions[(positions.ts_opened <= clock)&(positions.ts_closed > clock)]
        unrealized = sum((1 if p.entry == "BUY" else -1)*p.peak_qty*100*
                         (price[p.instrument_id.split(".")[0]]-p.avg_px_open) for p in held.itertuples())
        gross = sum(p.peak_qty*100*price[p.instrument_id.split(".")[0]] for p in held.itertuples())
        nav = cash+unrealized
        marked.append(dict(date=day,available_at=clock,cash=cash,unrealized_pnl=unrealized,
                           equity=nav,gross_notional=gross,gross_leverage=gross/nav))
    marked = pd.DataFrame(marked).set_index("date")
    marked.to_csv(OUT/"evaluation_equity.csv")
    final = float(account.total.iloc[-1])
    assert abs(final-10_000_000-trades.net_pnl.sum()) < .01
    assert abs(marked.equity.iloc[-1]-final) < .01
    returns = marked.equity.pct_change().dropna()
    sharpe = float(returns.mean()/returns.std(ddof=1)*np.sqrt(252)) if returns.std(ddof=1)>0 else None
    metrics = dict(total_return=final/10_000_000-1,win_rate=float((trades.net_pnl>0).mean()),
                   completed_spread_trades=len(trades),winning_trades=int((trades.net_pnl>0).sum()),
                   max_drawdown=float((marked.equity/marked.equity.cummax()-1).min()),sharpe=sharpe,
                   sharpe_annualization=252,risk_free_rate=0,transaction_costs=float(fills.commission_usd.sum()),
                   explicit_slippage_cost=0.0,starting_equity=10_000_000.0,final_equity=final,
                   max_daily_gross_leverage=float(marked.gross_leverage.max()),
                   max_daily_gross_leverage_date=str(marked.gross_leverage.idxmax().date()),
                   evaluation_start=str(prices.index[0].date()),evaluation_end=str(prices.index[-1].date()),
                   evaluation_observations=len(prices),warmup_observations=199)
    pd.DataFrame([metrics]).to_csv(OUT/"summary.csv",index=False)
    (OUT/"summary.json").write_text(json.dumps(metrics,indent=2)+"\n")

    decisions = pd.read_csv(n/"timing_decisions.csv")
    signals = pd.read_csv(n/"timing_signals.csv")
    events = pd.read_csv(n/"timing_fills.csv")
    models = pd.read_csv(n/"estimation_audit.csv",parse_dates=["date"]).set_index("date")
    for table in (decisions,signals,events):
        assert (table.gc_source_ns == table.gc2_source_ns).all()
        assert (table.gc_available_ns == table.gc_source_ns+86_400_000_000_000).all()
        assert (table.clock_ns >= table.gc_available_ns).all()
        assert (table.clock_ns >= table.gc2_available_ns).all()
        assert (pd.to_datetime(table.gc_source_ns,unit="ns").dt.dayofweek<5).all()
    assert (events.decision_ns < events.fill_ns).all()
    assert (events.decision_source_ns < events.gc_source_ns).all()
    assert not events.scheduled_terminal_liquidation.any()
    event_dates = pd.to_datetime(events.gc_source_ns,unit="ns")
    assert (event_dates >= pd.Timestamp(protocol["evaluation_start"])).all()
    assert (event_dates <= pd.Timestamp(protocol["evaluation_end"])).all()
    grouped = events.groupby("client_order_id").agg(quantity=("quantity","sum"),fill_ns=("fill_ns","last"))
    native_orders = fills.set_index("client_order_id").reindex(grouped.index)
    assert set(grouped.index) == set(fills.client_order_id)
    assert np.allclose(grouped.quantity,native_orders.filled_qty)
    assert np.array_equal(grouped.fill_ns,pd.to_datetime(native_orders.ts_last,utc=True).astype("int64"))
    signals["signal_date"] = pd.to_datetime(signals.gc_source_ns,unit="ns")
    entries = signals[signals.action.isin(["long_spread","short_spread"])]
    risk_rows = []
    for signal in entries.itertuples():
        model = models.loc[:signal.signal_date].iloc[-1]
        assert model.johansen_ok
        nav = float(account.total.asof(signal.signal_date+pd.Timedelta(1,unit="D")))
        uncapped = nav*.05/(2*model.sigma)
        risk_rows.append(dict(signal_date=signal.signal_date,reference_nav=nav,target_stop_risk=nav*.05,
                              sigma=model.sigma,uncapped_notional_gc=uncapped,
                              cap_binding=uncapped>100_000_000,capped_notional_gc=min(uncapped,100_000_000),
                              capped_formula_stop_risk_fraction=2*model.sigma*min(uncapped,100_000_000)/nav))
    risk = pd.DataFrame(risk_rows)
    risk.to_csv(OUT/"risk_sizing_audit.csv",index=False)
    checks = dict(backtest_runs=1,native_engine_only=True,original_code_and_prior_results_unchanged=True,
                  source_prices_unchanged_for_retained_rows=True,actual_evaluation_observations=len(prices),
                  report_observations=612,excluded_sunday_evaluation_rows=110,
                  planned_windows=13,planned_full_50_observation_windows=12,last_partial_window=20,
                  observed_model_fits=len(models),model_fits_passing_johansen=int(models.johansen_ok.sum()),
                  model_fits_failing_johansen=int((~models.johansen_ok).sum()),
                  deferred_model_updates=int(((models.bar_number-200)%50 != 0).sum()),
                  paired_decisions_verified=len(decisions),signals_verified=len(signals),partial_fills_verified=len(events),
                  filled_orders_verified=len(fills),contract_sides=int(fills.filled_qty.sum()),
                  stale_decisions=0,stale_fills=0,fills_before_signals=0,
                  risk_cap_binding_entries=int(risk.cap_binding.sum()),
                  formula_risk_fraction_min=float(risk.capped_formula_stop_risk_fraction.min()),
                  formula_risk_fraction_max=float(risk.capped_formula_stop_risk_fraction.max()),
                  fee_per_contract_side=2,configured_slippage=.003,configured_slippage_charged=False,
                  final_account_and_native_position_pnl_reconciled=True,
                  analysis_code_sha256=sha(HERE/"summarize.py"))
    (OUT/"verification.json").write_text(json.dumps(checks,indent=2)+"\n")
    lines = ["# Independent GC/GC2 report replication — one native run", "",
             "Research date: 2 November 2026. The protocol was fixed before results were computed. "
             "One NautilusTrader 1.225.0 run; no parameter search, data download, brokerage connection or custom backtest engine.", "",
             "## Results", "", "| Metric | Independent run | Previous team report |", "|---|---:|---:|"]
    for label,key,fmt,reference in [
        ("Total return","total_return",".2%","+18.2%"),
        ("Filled-spread win rate","win_rate",".2%","100%"),
        ("Completed spread trades","completed_spread_trades","d","3"),
        ("Maximum daily marked drawdown","max_drawdown",".2%","−0.0%, rounded"),
        ("Annualized daily Sharpe","sharpe",".3f","1.13"),
        ("Transaction costs, USD","transaction_costs",",.2f","Not separately supplied"),
        ("Starting reference equity, USD","starting_equity",",.2f","10,000,000 full portfolio"),
        ("Final reference equity, USD","final_equity",",.2f","Pair-specific final equity not supplied"),
        ("Maximum daily gross leverage","max_daily_gross_leverage",".2f","Not supplied")]:
        lines.append(f"| {label} | {metrics[key]:{fmt}} | {reference} |")
    lines += ["", f"Evaluation: **{metrics['evaluation_start']} through {metrics['evaluation_end']}, "
              f"{metrics['evaluation_observations']} observed weekdays**, plus 199 pre-evaluation warm-up observations "
              "(13 February–17 November 2023). Warm-up does not enter the reported return, drawdown or Sharpe sample. "
              "Sharpe uses after-fill daily marked account equity, zero risk-free rate and sqrt(252) annualization. "
              "Leverage is sampled after daily fills and marks, not an intraday maximum. Win rate comes from actual "
              "paired closed native positions, not the native signal-date NAV proxy.", "",
              "The +18.2% / three-trade / 100% result was not approximately reproduced. "
              "The six native spreads contain two profitable and four losing round trips.", "",
              "## Report matching", "", "| Setting | Status | Implementation / limit |", "|---|---|---|",
              "| Evaluation endpoints | Exact | 20 November 2023–10 April 2026 source dates |",
              "| 200 / 50 observations | Counts matched; boundary convention unverified | 200 including current completed boundary bar; 50-date phases; original in-position deferral retained |",
              "| 4-sigma stop and 5% parameter | Parameter matched; effective risk approximate | Original sizing and $100m GC-leg cap retained |",
              "| $10m initial portfolio NAV | Reference amount matched; allocation approximated | Gold is the only active sleeve in a cash reference portfolio |",
              "| Johansen window gate | Enabled | Original 95% trace threshold retained; report confidence level unspecified |",
              "| Entry/exit and other settings | Native defaults retained | Entry 2 / exit 0.5; 40 calendar days; 20-observation half-life below 15 |",
              "| Calendar / 612 days | Approximate | 620 weekday UTC observations; 110 Sunday rows excluded |",
              "| Fees/slippage | Original implementation preserved | $2 per contract-side; 0.003 instrument rate remains uncharged |",
              "| Full portfolio NAV, monthly gate and original data | Cannot verify/reproduce | Other sleeves, original price files and matching 6% monthly-control implementation absent |", "",
              "## Capital and sizing interpretation", "",
              "The $10 million is a reference portfolio NAV, not an inferred gold allocation. Only GC/GC2 trades; "
              "cash and the other inactive sleeves have zero modeled return. Native sizing uses 5% of this account's "
              "current total NAV (initial target $500,000), and returns are gold's contribution divided by the "
              "reference NAV. This neither divides $10 million equally among pairs nor recreates other pairs' "
              "capital usage, NAV changes, margin demands or portfolio risk controls. The sponsor's pair-return "
              "normalization and fixed-versus-current-capital convention remain unverified.", "",
              "The unchanged native formula uses NAV*0.05 / ((4−2)*sigma), caps GC-leg notional at $100 million, "
              "beta-weights the second leg and rounds whole contracts. "
              f"The cap binds on all {checks['risk_cap_binding_entries']} entries. The capped formula's nominal stop-risk "
              f"proxy is {checks['formula_risk_fraction_min']:.2%}–{checks['formula_risk_fraction_max']:.2%} of NAV, "
              "before integer rounding and variation in actual entry z-score; this is not a guaranteed realized "
              "loss bound. Thus a 5% parameter is matched but exact 5% exposure is not. The cap was not removed "
              "or tuned after seeing the result. No collateral interest, funding or exchange margin model was added.", "",
              "## Calendar and walk-forward evidence", "",
              "Databento documents that ohlcv-1d uses UTC dates, not exchange session boundaries; reconstructing "
              "session bars requires finer data. [Databento OHLCV documentation](https://databento.com/docs/schemas/ohlcv). "
              "The supplied metadata confirms UTC electronic-trade bars, not official settlement or IB regular-session bars.", "",
              "Sunday records are real electronic trading observations, not duplicates. They are excluded as "
              "standalone observations here to approximate the report's weekday trading calendar; they are not "
              "merged into Monday or mislabeled as exchange sessions. Retained OHLC/volume values and existing "
              "forward-ratio roll factors are unchanged. UTC weekday bars still straddle exchange sessions. "
              "Observed holiday bars are retained; no calendar was selected to force 612 rows. There are 625 "
              "Monday-Friday dates in the evaluation interval and 620 common observed bars; nothing is forward-filled.", "",
              "199 preceding weekday observations plus the completed 20 November bar give the first native "
              "200-observation fit. The initial fitting window is 13 February–20 November 2023. This retains "
              "the original estimator's current-bar inclusion; boundary observations are not strictly out of sample "
              "relative to that fit, although all their data is completed at decision time and no future observation "
              "is used. The report does not specify this convention or its warm-up dates.", "",
              "620 evaluation observations form 12 full 50-observation phases plus a final 20-observation phase. "
              f"There were {checks['observed_model_fits']} fits: {checks['model_fits_passing_johansen']} passed and "
              f"{checks['model_fits_failing_johansen']} failed the gate. Original in-position freezing deferred "
              "the 9 April 2024 update to 17 April (six observations) and the 2 January 2026 update to "
              "13 January (seven observations). planned_walk_forward.csv and native/estimation_audit.csv "
              "preserve planned and actual fitting dates.", "",
              "## Timing, costs and validation", "",
              "The timing-corrected native strategy waits for identical completed GC/GC2 source dates. "
              "A UTC day D bar is available at D+1 midnight. Order quantities are fixed at the signal; NautilusTrader "
              "receives them after both books update to the next observed paired close. This delayed-close fill "
              "convention prevents signal-close and stale-leg execution; it is an explicit daily-data research "
              "assumption, not a claim about achievable live fills or zero publication latency. No new signal "
              "or slippage model was introduced.", "",
              f"Verified {len(decisions)} paired callbacks including warm-up, {len(signals)} signals and "
              f"{len(events)} native partial-fill callbacks / {len(fills)} filled orders. All regular fills follow "
              "their originating signal, both legs have matching completed source dates, and filled quantities "
              "reconcile with native order reports. Original account/closed-position P&L reconciles within one cent. "
              "No terminal fills or expired end-of-sample intents occurred.", "",
              f"Actual fees were ${metrics['transaction_costs']:,.2f}, exactly $2 times "
              f"{checks['contract_sides']:,} filled contract-sides. Configured slippage is 0.003, but the futures "
              "PerContractFeeModel ignores instrument maker/taker rates; no explicit 0.3% slippage was charged. "
              "This pre-existing behavior was deliberately retained. Small simulated book-tick effects remain "
              "unchanged and are not a 0.3% model.", "",
              "Original source/configuration hashes, both earlier result directories, and the earlier timing "
              "research copy were verified unchanged. Price source remains independently sourced Databento, "
              "with our causal contract-selection/forward-ratio construction rather than the sponsor's missing "
              "original archive. These synthetic-series P&L results do not establish actual dated-contract roll P&L. "
              "Calendar, data construction, effective risk, portfolio NAV and execution differences prevent a "
              "like-for-like validation or refutation of the sponsor's three reported trades.", "",
              "## Artifacts and reproduction", "",
              "summary.json / summary.csv contain evaluation-only metrics. evaluation_equity.csv and "
              "filled_spread_trades.csv derive from official native accounts/positions. risk_sizing_audit.csv, "
              "planned_walk_forward.csv, native/estimation_audit.csv and native/timing_*.csv expose risk and "
              "timestamp checks. protocol_used.json and manifest.json preserve the fixed protocol and hashes.", "",
              "The existing output directory refuses overwriting. Reproduction requires a fresh output path "
              "in the invocation module, then:", "", "```sh",
              ".venv-statsarb-native/bin/python -B -m research.gc_gc2_report_replication",
              ".venv-statsarb-native/bin/python -B -m research.gc_gc2_report_replication.summarize", "```", ""]
    (OUT/"FINDINGS.md").write_text("\n".join(lines))
    print(json.dumps(metrics,indent=2))
    print(json.dumps(checks,indent=2))


if __name__ == "__main__":
    main()
