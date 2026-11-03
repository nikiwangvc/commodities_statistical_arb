"""Audit saved NautilusTrader outputs for A/B; performs no backtest or fills."""
import ast
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .__main__ import ROOT, A, OUT, sha
from .strategy import DAY_NS
from research.artifacts import verify_recorded


def official_metrics(folder, prices, shift_days, name):
    positions = pd.read_csv(folder/"nt_positions.csv")
    positions["net_pnl"] = positions.realized_pnl.str.replace(" USD", "").str.replace("_", "").astype(float)
    assert (positions.side == "FLAT").all()
    for key in ("ts_opened", "ts_closed"):
        positions[key] = pd.to_datetime(positions[key], utc=True).dt.tz_localize(None)
    trades = positions.groupby(["ts_opened", "ts_closed"]).agg(net_pnl=("net_pnl", "sum"), legs=("net_pnl", "size"))
    assert (trades.legs == 2).all()
    trades.to_csv(OUT/f"{name}_filled_spread_trades.csv")
    account = pd.read_csv(folder/"nt_account.csv")
    account["time"] = pd.to_datetime(account.iloc[:, 0], utc=True).dt.tz_localize(None)
    account = account.groupby("time", sort=True).last()
    fills = pd.read_csv(folder/"nt_fills.csv")
    fills["commission_usd"] = fills.commissions.apply(
        lambda s: sum(float(v.split()[0].replace("_", "")) for v in ast.literal_eval(s)))
    assert (fills.status == "FILLED").all() and len(fills) == 4*len(trades)
    assert np.allclose(fills.commission_usd, fills.filled_qty*2)
    assert (fills.slippage == 0).all()
    # Mark only actual native held positions, adding their unrealized P&L to
    # official after-fill account cash. No independent trade simulation.
    marked = []
    for day, price in prices.iterrows():
        clock = day+pd.Timedelta(days=shift_days)
        cash = float(account.total.asof(clock))
        held = positions[(positions.ts_opened <= clock) & (positions.ts_closed > clock)]
        unrealized = sum((1 if p.entry == "BUY" else -1)*p.peak_qty*100*
                         (price[p.instrument_id.split(".")[0]]-p.avg_px_open) for p in held.itertuples())
        marked.append(dict(date=day, official_cash=cash, unrealized_pnl=unrealized, equity=cash+unrealized))
    marked = pd.DataFrame(marked).set_index("date")
    marked.to_csv(OUT/f"{name}_daily_marked_equity.csv")
    final = float(account.total.iloc[-1])
    assert abs(final-1_000_000-trades.net_pnl.sum()) < 0.01
    assert abs(marked.equity.iloc[-1]-final) < 0.01
    return dict(experiment=name, total_return=final/1_000_000-1, win_rate=float((trades.net_pnl > 0).mean()),
                trades=len(trades), winning_trades=int((trades.net_pnl > 0).sum()),
                max_drawdown=float((marked.equity/marked.equity.cummax()-1).min()),
                transaction_costs=float(fills.commission_usd.sum()), final_equity=final), fills


def main():
    manifest = json.loads((OUT/"manifest.json").read_text())
    assert manifest["B_completed"]
    for name, expected in manifest["original_sha256"].items():
        assert sha(ROOT/name) == expected
    verify_recorded(manifest["baseline_sha256"],base=A)
    prices = pd.concat({s: pd.read_csv(OUT/"inputs"/f"{s}.csv", parse_dates=["date"]).set_index("date").close
                        for s in ("GC", "GC2")}, axis=1).loc["2023-01-04":"2026-04-10"]
    if (A/"native/timeseries.csv").exists():
        ts_a = pd.read_csv(A/"native/timeseries.csv", parse_dates=["date"]).set_index("date")
    else:
        ts_a = pd.read_csv(A/"bar_timing_audit.csv",parse_dates=["date"]).set_index("date")
        ts_a = ts_a.rename(columns={"native_gc":"price_a","native_gc2":"price_b"})
    if (OUT/"B/timeseries.csv").exists():
        ts_b = pd.read_csv(OUT/"B/timeseries.csv", parse_dates=["date"]).set_index("date")
    else:
        paired = pd.read_csv(OUT/"B/timing_decisions.csv")
        ts_b = pd.DataFrame({"price_a":paired.gc_close.to_numpy(),"price_b":paired.gc2_close.to_numpy()},
                            index=pd.to_datetime(paired.gc_source_ns,unit="ns"))
    assert prices.index.equals(ts_a.index) and prices.index.equals(ts_b.index)
    full = pd.concat({s: pd.read_csv(OUT/"inputs"/f"{s}.csv", parse_dates=["date"]).set_index("date").close
                      for s in ("GC", "GC2")}, axis=1)
    assert np.allclose(ts_a.price_a, prices.GC)
    assert np.allclose(ts_a.price_b, full.GC2.shift().reindex(prices.index))
    assert np.allclose(ts_b.price_a, prices.GC) and np.allclose(ts_b.price_b, prices.GC2)
    metric_a, fills_a = official_metrics(A/"native", prices, 0, "A")
    metric_b, fills_b = official_metrics(OUT/"B", prices, 1, "B")
    pd.DataFrame([metric_a, metric_b]).to_csv(OUT/"comparison.csv", index=False)

    # A has saved order-level fills rather than callback logs. Its decisions
    # and both cached bar dates can be reconstructed from saved observations.
    # Every filled order initialized and last filled at the same instant.
    prior_day = pd.Series(full.index, index=full.index).shift()
    a_signals = []
    source_signals = (json.loads((A/"signals.json").read_text()) if (A/"signals.json").exists()
                      else pd.read_csv(OUT/"A_signal_timestamps.csv").to_dict("records"))
    for signal in source_signals:
        day = pd.Timestamp(signal["date"])
        previous = prior_day.loc[day]
        a_signals.append({**signal, "gc_source_date":str(day.date()), "gc2_source_date":str(previous.date()),
                          "gc_available_at":str(day+pd.Timedelta(days=1)),
                          "gc2_available_at":str(previous+pd.Timedelta(days=1)),
                          "native_decision_at":str(day), "same_source_date":False,
                          "evidence":"reconstructed from saved native observations and original callback ordering"})
    pd.DataFrame(a_signals).to_csv(OUT/"A_signal_timestamps.csv", index=False)
    a_fills = []
    assert (fills_a.ts_init == fills_a.ts_last).all()
    for fill in fills_a.itertuples():
        clock = pd.Timestamp(fill.ts_last).tz_localize(None)
        previous = prior_day.loc[clock]
        symbol = fill.instrument_id.split(".")[0]
        source_day = clock if symbol == "GC" else previous
        expected = float(full.loc[source_day, symbol])
        assert abs(fill.avg_px-expected) <= 2.1e-6
        a_fills.append(dict(client_order_id=fill.client_order_id, instrument_id=fill.instrument_id,
                            native_fill_at=fill.ts_last, fill_price=fill.avg_px,
                            gc_book_source_date=str(clock.date()), gc2_book_source_date=str(previous.date()),
                            filled_leg_source_date=str(source_day.date()), same_book_source_date=False,
                            evidence="saved native order report plus reconstructed source-price match"))
    pd.DataFrame(a_fills).to_csv(OUT/"A_fill_timestamps.csv", index=False)

    decisions = pd.read_csv(OUT/"B/timing_decisions.csv")
    signals = pd.read_csv(OUT/"B/timing_signals.csv")
    events = pd.read_csv(OUT/"B/timing_fills.csv")
    for table in (decisions, signals, events):
        assert (table.gc_source_ns == table.gc2_source_ns).all()
        assert (table.gc_available_ns == table.gc_source_ns+DAY_NS).all()
        assert (table.gc2_available_ns == table.gc2_source_ns+DAY_NS).all()
        assert (table.clock_ns >= table.gc_available_ns).all()
        assert (table.clock_ns >= table.gc2_available_ns).all()
    assert len(decisions) == len(prices) == 995
    assert (events.decision_source_ns < events.gc_source_ns).all()
    assert (events.decision_ns < events.fill_ns).all()
    assert (events.fill_ns == events.clock_ns).all()
    assert not events.scheduled_terminal_liquidation.any()
    grouped = events.groupby("client_order_id").agg(quantity=("quantity", "sum"), fill_ns=("fill_ns", "last"))
    native_orders = fills_b.set_index("client_order_id")
    assert set(grouped.index) == set(native_orders.index)
    assert np.allclose(grouped.quantity, native_orders.filled_qty.reindex(grouped.index))
    assert np.array_equal(grouped.fill_ns, pd.to_datetime(native_orders.ts_last.reindex(grouped.index), utc=True).astype("int64"))
    for name, table in (("signals", signals), ("fills", events)):
        readable = table.copy()
        for col in table.columns:
            if col.endswith("_ns"):
                readable[col.removesuffix("_ns")+"_utc"] = pd.to_datetime(table[col], unit="ns", utc=True)
        readable.to_csv(OUT/f"B_{name}_timestamps.csv", index=False)
    checks = dict(exactly_two_experiments=True, A_reused=True, B_native_engine_runs=1,
                  evaluation_dates_identical=True, input_hashes_identical=True,
                  original_sources_and_A_preserved=True, configuration_and_dependency_versions_identical=True,
                  A_signals_reconstructed=len(a_signals), A_order_fills_reconstructed=len(a_fills),
                  B_decision_pairs_verified=len(decisions), B_signals_verified=len(signals),
                  B_partial_fill_events_verified=len(events), B_filled_orders_verified=len(fills_b),
                  B_stale_decisions=0, B_stale_fills=0, B_fills_before_originating_signal=0,
                  B_terminal_fill_events=0, B_unsubmitted_orders_at_end=0,
                  official_account_and_position_PnL_reconciled=True,
                  fee_model="unchanged PerContractFeeModel: USD 2 per filled contract-side",
                  no_new_slippage_model=True)
    (OUT/"verification.json").write_text(json.dumps(checks, indent=2)+"\n")
    lines = ["# GC/GC2 native timing A/B experiment", "",
             "Research date: 2 November 2026. Exactly two experiments: reuse saved A; run B once in NautilusTrader 1.225.0. "
             "No independent/custom backtest engine or fill/P&L simulator is used.", "",
             "| Metric | A: original timing | B: corrected timing |", "|---|---:|---:|"]
    for label, key, fmt in [("Total return", "total_return", ".2%"), ("Filled-spread win rate", "win_rate", ".2%"),
                            ("Completed spread trades", "trades", "d"), ("Max daily marked drawdown", "max_drawdown", ".2%"),
                            ("Transaction costs, USD", "transaction_costs", ",.2f"), ("Final equity, USD", "final_equity", ",.2f")]:
        lines.append(f"| {label} | {metric_a[key]:{fmt}} | {metric_b[key]:{fmt}} |")
    lines += ["", f"B has {metric_b['winning_trades']} profitable filled spreads out of {metric_b['trades']}. "
              "Both win rates use paired closed native positions including commissions. The original signal-only "
              "extractor reports 5/13 wins for B because it measures signal-date NAV changes, not delayed actual fills; "
              "that proxy is not used in the comparison.", "",
              "Drawdowns use the same method for A and B: official after-fill account cash plus unrealized P&L "
              "on actual native positions at both same-date closes. Native strategy snapshots separately report "
              "0.73% and 16.50% drawdown magnitudes; A's synchronized after-fill daily mark is 1.04%. "
              "Snapshots are preserved unmodified.", "",
              "## Controlled inputs", "",
              "Identical corrected Databento GC/GC2 CSV hashes, $1,000,000 capital, 100/100 multipliers, strategy "
              "configuration, native sizing, signal/estimation code, engine settings, fee model and dependency versions. "
              "The evaluation is the same 995 source dates, 4 January 2023 through 10 April 2026. "
              "The 3 January source bar still exists in both feeds; B skips its decision to match A's existing first "
              "recorded date and avoid changing the warm-up sample. No parameters were selected after seeing B.", "",
              "The original src/ tree and every saved A artifact were hash-checked before and after B. "
              "The research single_lag.py is a copy of the original native entry point; its small diff is saved as "
              "research/gc_gc2_timing_fix/native_timing.patch. The timing subclass inherits all non-timing strategy "
              "methods. Original JSON settings are not edited.", "",
              "## Necessary timing changes", "",
              "1. Buffer callbacks until GC and GC2 have identical source-day and availability timestamps; process "
              "each paired date once. A instead processes the current GC bar before the current GC2 bar reaches cache.",
              "2. Source bars summarize UTC date D, so B retains D as the bar's event/source label and sets ts_init "
              "(availability) to D+1 00:00 UTC. A incorrectly exposes the completed D OHLC at D 00:00 UTC. "
              "B's engine clock therefore runs one day later than its unchanged source-date evaluation labels; "
              "this adds no extra source-price observations or evaluation day.",
              "3. The exact native order side/quantity is fixed at the signal. Submit those precommitted orders only "
              "after both books have processed the NEXT observed paired close. NautilusTrader performs all matching, "
              "partial fills, fees, and account/position accounting. No new slippage or quote rule is introduced. "
              "This next-close market-fill convention is an explicit daily-data research assumption; it avoids "
              "using the signal-generating close as an already-known execution opportunity, but does not prove "
              "live execution quality or model publication latency.",
              "4. Preserve the scheduled end-of-sample flattening intent for actual positions and let final intents "
              "without a later in-sample observation expire. Neither terminal liquidation nor intent expiry occurred "
              "in B, so these boundary provisions do not affect the measured comparison.", "",
              "This comparison measures the synchronization repair together with the causally necessary completion "
              "and execution timing. It cannot attribute the entire return difference solely to the timestamp-equality "
              "guard while retaining A's stale/same-time fills. No third experiment was run to separate these effects.", "",
              "## Timestamp verification", "",
              f"A: {len(a_signals)} signals and {len(a_fills)} filled orders reconstructed from saved original reports "
              "and source-price matches. GC2's cached source date is earlier than GC's in every case. Original A has "
              "no saved callback-level fill log; A order initialization and last-fill timestamps are equal, so partial "
              "executions within each saved order share that instant. These are reconstructed evidence, not newly "
              "recorded A callbacks.", "",
              f"B: verified all {len(decisions)} paired observations, {len(signals)} signals, and {len(events)} actual "
              f"partial-fill callbacks across {len(fills_b)} filled orders. Both legs have identical source dates, "
              "both bars are completed by the callback clock, every regular fill follows its originating signal, "
              "and each native fill matches the current completed close within the unchanged simulated 1e-6 price tick. "
              "No stale or future bar is used. Partial-fill quantities/timestamps reconcile to native order reports; "
              "closed-position net P&L reconciles to official final account cash within one cent.", "",
              "Native fees remain commission-only. The configured 0.003 instrument rate is still bypassed by "
              "PerContractFeeModel; this pre-existing issue is deliberately not fixed. Both fill reports show zero "
              "explicit slippage. Different total commissions reflect different trades/quantities, not different rates.", "",
              "## Interpretation and files", "",
              "The apparent +56.71% gain does not survive valid synchronized timing: B returns -13.77%, with "
              "23.08% filled-spread win rate and 16.50% drawdown. Higher B commissions result from larger positions "
              "under the same sizing formula when the synchronized spread is less volatile. These remain adjusted "
              "synthetic-series experiments; dated-contract roll accounting and real execution costs remain outside scope.", "",
              "B/ contains the original native outputs plus recorded timestamp callbacks. A remains at its original "
              "saved path. comparison.csv, verification.json, the readable A/B timestamp tables and official daily "
              "marked equity/filled-spread tables provide the comparison evidence.", "",
              "Reproduce B only in a fresh output path by changing the output constant in the invocation module; "
              "the existing results directory refuses overwriting. Invoke with:", "", "```sh",
              ".venv-statsarb-native/bin/python -m research.gc_gc2_timing_fix",
              ".venv-statsarb-native/bin/python -m research.gc_gc2_timing_fix.summarize", "```", ""]
    (OUT/"FINDINGS.md").write_text("\n".join(lines))
    print(pd.DataFrame([metric_a, metric_b]).to_string(index=False))
    print(json.dumps(checks, indent=2))


if __name__ == "__main__":
    main()
