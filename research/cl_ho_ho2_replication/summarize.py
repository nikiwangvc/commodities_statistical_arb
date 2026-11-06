"""Analyze the saved native fills, account and positions of one run; never simulates trading.

Reconciles every fill with the timing audit (each fill happens at the next paired
close after its decision), re-derives entry sizes, rebuilds a daily marked equity
curve from native positions, and checks that cash/positions/fills tie out.

    python3 -B -m research.cl_ho_ho2_replication.summarize cl_ho
"""
import ast
import json
import sys

import numpy as np
import pandas as pd

from .__main__ import HERE, ROOT, load_config, sha

DAY_NS = 86_400_000_000_000


def read_csv(path):
    try:
        return pd.read_csv(path)
    except (pd.errors.EmptyDataError, FileNotFoundError):
        return pd.DataFrame()


def usd(value):
    if pd.isna(value):
        return 0.0
    return float(str(value).split()[0].replace("_", "").replace(",", ""))


def verify_preservation(manifest):
    """Every file recorded before the run is still present and unchanged (this module excepted)."""
    name = str((HERE / "summarize.py").relative_to(ROOT))
    for rel, digest in manifest["protected_sha256"].items():
        if rel != name:
            assert sha(ROOT / rel) == digest, f"Changed after the run: {rel}"


def main(name):
    _, OUT = load_config(name)
    manifest = json.loads((OUT / "manifest.json").read_text())
    config = json.loads((OUT / "config_used.json").read_text())
    params = json.loads((OUT / "params_used.json").read_text())
    assert manifest["completed"] and manifest["backtest_runs"] == 1
    verify_preservation(manifest)
    assets = config["assets"]
    mult = {f"{s}.SIM": m for s, m in zip(assets, config["multipliers"])}
    sym_mult = dict(zip(assets, config["multipliers"]))
    n = OUT / "native"
    positions, fills = read_csv(n / "nt_positions.csv"), read_csv(n / "nt_fills.csv")
    decisions, signals = read_csv(n / "timing_decisions.csv"), read_csv(n / "timing_signals.csv")
    events, sizing, models = read_csv(n / "timing_fills.csv"), read_csv(n / "sizing_audit.csv"), read_csv(n / "estimation_audit.csv")
    unsubmitted = read_csv(n / "timing_unsubmitted_at_end.csv")
    account = read_csv(n / "nt_account.csv")
    account["time"] = pd.to_datetime(account.iloc[:, 0], utc=True).dt.tz_localize(None)
    account = account.groupby("time", sort=True).last()
    account["total"] = pd.to_numeric(account.total)
    all_prices = pd.concat({s: pd.read_csv(OUT / "inputs" / f"{s}.csv", parse_dates=["date"]).set_index("date").close
                            for s in assets}, axis=1)
    prices = all_prices.loc[config["evaluation_start"]:config["evaluation_end"]]
    first = manifest["input_details"][assets[0]]
    assert len(prices) == first["evaluation_rows"] and len(all_prices) == first["staged_rows"]
    assert all_prices.notna().all().all() and (prices.index.day_of_week < 5).all()

    if not positions.empty:
        positions["net_pnl"] = positions.realized_pnl.apply(usd)
        for c in ("ts_opened", "ts_closed"):
            positions[c] = pd.to_datetime(positions[c], utc=True, errors="coerce").dt.tz_localize(None)
        closed = positions[positions.side == "FLAT"].copy()
        trades = closed.groupby(["ts_opened", "ts_closed"]).agg(net_pnl=("net_pnl", "sum"), legs=("net_pnl", "size"))
        assert (trades.legs == 2).all()
        trades["holding_days"] = [(b - a).days for a, b in trades.index]
        open_positions = positions[positions.side != "FLAT"].copy()
    else:
        trades = pd.DataFrame(columns=["net_pnl", "legs", "holding_days"])
        open_positions = positions.copy()
    trades.to_csv(OUT / "completed_spread_trades.csv")
    open_positions.to_csv(OUT / "open_positions_at_end.csv", index=False)

    fees = 0.0
    if not fills.empty:
        assert (fills.status == "FILLED").all()
        fills["commission_usd"] = fills.commissions.apply(lambda s: sum(usd(v) for v in ast.literal_eval(s)))
        assert np.allclose(fills.commission_usd, fills.filled_qty * params["fee"], rtol=0, atol=.005)
        assert (fills.slippage == 0).all()
        fees = float(fills.commission_usd.sum())
    for table in (decisions, signals, events):
        if table.empty:
            continue
        assert (table.a_source_ns == table.b_source_ns).all()
        assert (table.a_available_ns == table.a_source_ns + DAY_NS).all()
        assert (table.b_available_ns == table.b_source_ns + DAY_NS).all()
        assert (table.clock_ns >= table.a_available_ns).all() and (table.clock_ns >= table.b_available_ns).all()
    ns_index = all_prices.index.as_unit("ns")      # pandas >= 3 may parse dates at us/s resolution
    next_observation = dict(zip(ns_index[:-1].asi8, ns_index[1:].asi8))
    if not events.empty:
        assert not events.scheduled_terminal_liquidation.any()
        assert (events.decision_ns < events.fill_ns).all()
        assert (events.decision_source_ns < events.a_source_ns).all()
        assert all(next_observation[int(r.decision_source_ns)] == int(r.a_source_ns) for r in events.itertuples())
        grouped = events.groupby("client_order_id").agg(quantity=("quantity", "sum"), fill_ns=("fill_ns", "last"))
        native_orders = fills.set_index("client_order_id").reindex(grouped.index)
        assert set(grouped.index) == set(fills.client_order_id)
        assert np.allclose(grouped.quantity, native_orders.filled_qty, rtol=0, atol=1e-8)
        assert np.array_equal(grouped.fill_ns, pd.to_datetime(native_orders.ts_last, utc=True).dt.as_unit("ns").astype("int64"))
        sides = fills.set_index("client_order_id").side.to_dict()
        events["signed_qty"] = events.apply(lambda r: r.quantity * (1 if sides[r.client_order_id] == "BUY" else -1), axis=1)
        expected_close = np.where(events.instrument_id == f"{assets[0]}.SIM", events.a_close, events.b_close)
        assert np.allclose(events.price, expected_close, rtol=0, atol=2.1e-6)
        assert abs(sum(events.commission.apply(usd)) - fees) < .01

    marked = []
    for day, price in prices.iterrows():
        clock = day + pd.Timedelta(days=1)
        cash = float(account.total.asof(clock))
        held = positions[(positions.ts_opened <= clock) & (positions.ts_closed.isna() | (positions.ts_closed > clock))] \
            if not positions.empty else positions
        unrealized = gross = 0.0
        for p in held.itertuples():
            symbol = p.instrument_id.split(".")[0]
            direction = 1 if p.entry == "BUY" else -1
            unrealized += direction * p.peak_qty * sym_mult[symbol] * (price[symbol] - p.avg_px_open)
            gross += p.peak_qty * sym_mult[symbol] * price[symbol]
        nav = cash + unrealized
        marked.append(dict(date=day, available_at=clock, cash=cash, unrealized_pnl=unrealized,
                           equity=nav, gross_notional=gross, gross_leverage=gross / nav))
    marked = pd.DataFrame(marked).set_index("date")
    marked.to_csv(OUT / "evaluation_equity.csv")
    initial = config["initial_reference_capital"]
    final = float(marked.equity.iloc[-1])
    signed_fill_notional = final_inventory = 0.0
    if not events.empty:
        signed_fill_notional = float((events.signed_qty * events.price * events.instrument_id.map(mult)).sum())
        for iid, quantity in events.groupby("instrument_id").signed_qty.sum().items():
            final_inventory += quantity * mult[iid] * float(prices[iid.split(".")[0]].iloc[-1])
            actual = open_positions.loc[open_positions.instrument_id == iid] if not open_positions.empty else open_positions
            native_quantity = sum((1 if p.side == "LONG" else -1) * p.quantity for p in actual.itertuples())
            assert np.isclose(quantity, native_quantity, rtol=0, atol=1e-8)
    fill_identity_equity = initial - signed_fill_notional - fees + final_inventory
    assert abs(final - fill_identity_equity) < .05, (final, fill_identity_equity)
    realized = float(positions.net_pnl.sum()) if not positions.empty else 0.0
    assert abs(float(account.total.iloc[-1]) - initial - realized) < .05
    equity_with_initial = pd.concat([pd.Series([initial], index=[prices.index[0] - pd.Timedelta(days=1)]), marked.equity])
    returns = equity_with_initial.pct_change().dropna()
    sharpe = float(returns.mean() / returns.std(ddof=1) * np.sqrt(252)) if returns.std(ddof=1) > 0 else None
    years = len(prices) / 252
    metrics = dict(pair=config["pair"], total_return=final / initial - 1,
                   apy=(final / initial) ** (1 / years) - 1, sharpe=sharpe, sharpe_annualization=252, risk_free_rate=0,
                   max_drawdown=float((equity_with_initial / equity_with_initial.cummax() - 1).min()),
                   completed_spread_trades=len(trades), winning_trades=int((trades.net_pnl > 0).sum()),
                   win_rate=float((trades.net_pnl > 0).mean()) if len(trades) else None,
                   avg_holding_days=float(trades.holding_days.mean()) if len(trades) else None,
                   max_daily_gross_leverage=float(marked.gross_leverage.max()),
                   max_daily_gross_leverage_date=str(marked.gross_leverage.idxmax().date()),
                   commissions_usd=fees, explicit_slippage_usd=0.0, configured_slippage=params["slippage"],
                   configured_slippage_applied=False, financing_usd=0.0, starting_equity=initial, final_equity=final,
                   final_cash=float(account.total.iloc[-1]), final_unrealized_pnl=float(marked.unrealized_pnl.iloc[-1]),
                   open_native_positions_at_end=len(open_positions), evaluation_start=str(prices.index[0].date()),
                   evaluation_end=str(prices.index[-1].date()), evaluation_observations=len(prices),
                   warmup_observations=first["warmup_rows"], reported_reference=config["reported_reference"])
    sizing_checks = []
    if not sizing.empty:
        orders = fills.set_index("client_order_id")
        for row in sizing.itertuples():
            assert (row.multiplier_a, row.multiplier_b) == tuple(config["multipliers"])
            assert row.qty_a == round(row.expected_qty_a_unrounded) and row.qty_b == round(row.expected_qty_b_unrounded)
            assert np.isclose(row.notional_a, row.qty_a * row.price_a * row.multiplier_a, rtol=1e-13)
            assert np.isclose(row.notional_b, row.qty_b * row.price_b * row.multiplier_b, rtol=1e-13)
            assert orders.loc[row.order_id_a, "filled_qty"] == row.qty_a
            assert orders.loc[row.order_id_b, "filled_qty"] == row.qty_b
            model = models.loc[pd.to_datetime(models.date) <= pd.Timestamp(row.signal_date)].iloc[-1]
            assert model.johansen_ok
            sizing_checks.append(dict(signal_date=row.signal_date, quantity_a=row.qty_a, quantity_b=row.qty_b,
                                      gross_notional_to_nav=row.gross_notional_to_nav,
                                      formula_verified=True, native_fills_match=True))
    pd.DataFrame(sizing_checks).to_csv(OUT / "sizing_verification.csv", index=False)
    planned = pd.read_csv(OUT / "planned_walk_forward.csv")
    checks = dict(backtest_runs=1, native_engine_only=True, original_code_data_and_prior_results_unchanged=True,
                  paired_callbacks=len(decisions), signals=len(signals), native_fill_events=len(events),
                  filled_orders=len(fills), total_contract_sides=int(fills.filled_qty.sum()) if not fills.empty else 0,
                  all_fills_on_exact_next_paired_observation=True, unsubmitted_end_intents=len(unsubmitted),
                  planned_windows=len(planned), model_fits=len(models),
                  johansen_passing_fits=int(models.johansen_ok.sum()) if not models.empty else 0,
                  johansen_failing_fits=int((~models.johansen_ok).sum()) if not models.empty else 0,
                  deferred_model_updates=int(((models.bar_number - 200) % 50 != 0).sum()) if not models.empty else 0,
                  entries_sizing_verified=len(sizing_checks),
                  cap_binding_entries=int(sizing.cap_binding.sum()) if not sizing.empty else 0,
                  max_entry_gross_notional_to_nav=float(sizing.gross_notional_to_nav.max()) if not sizing.empty else None,
                  fill_identity_equity=fill_identity_equity, fill_identity_residual_usd=final - fill_identity_equity,
                  native_account_position_pnl_residual_usd=float(account.total.iloc[-1]) - initial - realized,
                  fee_per_contract_side=params["fee"], slippage_applied=False, financing_applied=False,
                  analysis_code_sha256=sha(HERE / "summarize.py"))
    verify_preservation(manifest)
    (OUT / "summary.json").write_text(json.dumps(metrics, indent=2) + "\n")
    pd.DataFrame([{k: v for k, v in metrics.items() if k != "reported_reference"}]).to_csv(OUT / "summary.csv", index=False)
    (OUT / "verification.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(json.dumps(metrics, indent=2))
    print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 -B -m research.cl_ho_ho2_replication.summarize {cl_ho|ho_ho2}")
    main(sys.argv[1])
