"""Run the unchanged native GC/GC2 backtest on corrected historical prices.

No live runner, broker adapter, credential, or data downloader is used.
Example:
    .venv-statsarb-native/bin/python scripts/backtest_native_gc.py \
        --output-dir data/future/backtest/native_gc_gc2_20261102
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def original_hashes():
    return {str(p.relative_to(ROOT)): digest(p) for p in sorted((ROOT/"src").rglob("*"))
            if p.is_file() and p.suffix in (".py", ".json")}


def analyze(out):
    """Read saved native reports; never alter the strategy, engine, or its fills."""
    import numpy as np
    import pandas as pd

    fills = pd.read_csv(out/"native/nt_fills.csv")
    fills["date"] = pd.to_datetime(fills.ts_last, utc=True).dt.tz_localize(None)
    fills["commission_usd"] = fills.commissions.apply(
        lambda s: sum(float(x.split()[0].replace("_", "")) for x in ast.literal_eval(s)))
    positions = pd.read_csv(out/"native/nt_positions.csv")
    positions["net_pnl"] = positions.realized_pnl.str.replace(" USD", "").str.replace("_", "").astype(float)
    assert (positions.side == "FLAT").all(), "Native engine left open positions"
    trades = positions.groupby(["ts_opened", "ts_closed"]).agg(net_pnl=("net_pnl", "sum"), legs=("net_pnl", "size"))
    assert (trades.legs == 2).all(), "Each completed spread must contain two legs"
    trades.to_csv(out/"filled_spread_trades.csv")
    account = pd.read_csv(out/"native/nt_account.csv")
    final_equity = float(account.total.iloc[-1])
    assert abs(final_equity-1_000_000-positions.net_pnl.sum()) < 0.01
    assert np.allclose(fills.commission_usd, fills.filled_qty*2)
    assert len(fills) == len(trades)*4 and (fills.status == "FILLED").all()

    prices = pd.concat({s: pd.read_csv(out/"inputs"/f"{s}.csv", parse_dates=["date"]).set_index("date").close
                        for s in ("GC", "GC2")}, axis=1)
    # Futures NAV identity: initial capital - signed fill notionals - fees +
    # current signed position notionals. The intermediate cashflow balance is
    # an accounting identity, not a claim about margin cash flows.
    balance, qty, rows = 1_000_000.0, {"GC": 0.0, "GC2": 0.0}, []
    for date, price in prices.iterrows():
        for fill in fills[fills.date == date].itertuples():
            symbol = fill.instrument_id.split(".")[0]
            delta = fill.filled_qty*(1 if fill.side == "BUY" else -1)
            balance -= delta*fill.avg_px*100+fill.commission_usd
            qty[symbol] += delta
        equity = balance+sum(qty[s]*price[s]*100 for s in qty)
        gross = sum(abs(qty[s])*price[s]*100 for s in qty)
        rows.append(dict(date=date, equity=equity, gross_notional=gross,
                         gross_leverage=gross/equity, qty_gc=qty["GC"], qty_gc2=qty["GC2"]))
    marked = pd.DataFrame(rows).set_index("date")
    # Aggregated average fill prices omit per-partial-fill USD cent rounding.
    # Exact official account/position reconciliation is checked separately.
    rounding_gap = float(marked.equity.iloc[-1]-final_equity)
    assert abs(rounding_gap) < 0.05 and all(q == 0 for q in qty.values())
    marked.to_csv(out/"reconstructed_eod.csv")
    retained = None
    if (out/"native/timeseries.csv").exists():
        native_ts = pd.read_csv(out/"native/timeseries.csv", parse_dates=["date"]).set_index("date")
    else:
        retained = json.loads((out/"audit.json").read_text())["native_metrics"]
        timing = pd.read_csv(out/"bar_timing_audit.csv",parse_dates=["date"]).set_index("date")
        native_ts = timing.rename(columns={"native_gc":"price_a","native_gc2":"price_b"})
        native_ts["equity"] = marked.equity.reindex(native_ts.index)
    stale = np.isclose(native_ts.price_b, prices.GC2.shift().reindex(native_ts.index), atol=1e-6, rtol=0)
    timing = pd.DataFrame({"native_gc":native_ts.price_a, "current_gc":prices.GC.reindex(native_ts.index),
                           "native_gc2":native_ts.price_b, "current_gc2":prices.GC2.reindex(native_ts.index),
                           "previous_gc2":prices.GC2.shift().reindex(native_ts.index), "uses_previous_gc2":stale})
    timing.to_csv(out/"bar_timing_audit.csv")
    reported = (json.loads((out/"native_returned_metrics.json").read_text())
                if (out/"native_returned_metrics.json").exists()
                else {"max_drawdown":retained["reported_snapshot_max_drawdown"]})
    entry_gross = (positions.peak_qty*positions.avg_px_open*100).groupby(positions.ts_opened).sum()
    entry_gross.index = pd.to_datetime(entry_gross.index, utc=True).tz_localize(None)
    native = dict(runner="original_native", total_return=final_equity/1_000_000-1,
                  win_rate=float((trades.net_pnl > 0).mean()), trades=len(trades),
                  max_drawdown=float((marked.equity/marked.equity.cummax()-1).min()),
                  reported_snapshot_max_drawdown=reported["max_drawdown"],
                  max_daily_gross_leverage=float(marked.gross_leverage.max()),
                  max_entry_gross_leverage=(retained["max_entry_gross_leverage"] if retained else
                                           float((entry_gross/native_ts.equity.reindex(entry_gross.index)).max())),
                  transaction_costs=float(fills.commission_usd.sum()), explicit_slippage_cost=0.0,
                  final_equity=final_equity)

    manifest = json.loads((out/"manifest.json").read_text())
    assert manifest["original_sha256"] == original_hashes()
    pd.DataFrame([native]).to_csv(out/"summary.csv", index=False)
    audit = dict(analysis_runner_sha256=digest(Path(__file__)), native_metrics=native,
                 stale_gc2_rows=int(stale.sum()), native_rows=len(native_ts),
                 actual_commission_per_contract_side=2.0,
                 filled_contract_sides=int(fills.filled_qty.sum()),
                 reported_order_slippage_values=fills.slippage.unique().tolist(),
                 official_account_minus_sum_position_net=final_equity-1_000_000-positions.net_pnl.sum(),
                 aggregated_fill_rounding_gap_usd=rounding_gap,
                 leverage_definition="Maximum daily gross marked notional / after-fill NAV; not an intraday maximum",
                 original_sources_and_configs_unchanged=True)
    (out/"audit.json").write_text(json.dumps(audit, indent=2)+"\n")
    lines = ["# Native GC/GC2 backtest findings", "",
             "Historical backtest completed 2 November 2026 using the unchanged original strategy/settings, "
             "$1,000,000 initial capital, and corrected Databento GC/GC2 inputs.", "",
             "Environment: `.venv-statsarb-native`, Python 3.12.15, NautilusTrader 1.225.0. "
             "Exact dependencies are recorded in requirements-installed.txt.", "",
             "| Metric | Native engine |", "|---|---:|"]
    for label, key, fmt in [("Total return", "total_return", ".2%"), ("Win rate", "win_rate", ".1%"),
                            ("Completed spread trades", "trades", "d"),
                            ("Daily marked max drawdown", "max_drawdown", ".2%"),
                            ("Max daily gross leverage", "max_daily_gross_leverage", ".2f"),
                            ("Transaction costs, USD", "transaction_costs", ",.2f"),
                            ("Final equity, USD", "final_equity", ",.2f")]:
        lines.append(f"| {label} | {native[key]:{fmt}} |")
    lines += ["", f"The original strategy snapshots report {reported['max_drawdown']:.2%} drawdown. "
              "The table uses after-fill daily NAV reconstructed from the native fills and both same-date closes. "
              "Leverage is a daily sampled gross-notional/NAV maximum, not an intraday maximum.", "",
              f"All {int(stale.sum())}/{len(native_ts)} native strategy observations use the previous GC2 close "
              "alongside the current GC close. The callback reads the cached second leg without checking its timestamp. "
              "This also permits stale-price execution and undermines interpretation of the reported profits.", "",
              "The futures PerContractFeeModel charges $2 per contract-side. The configured 0.003 instrument "
              "maker/taker rate is not charged by this fee model; native fill-report slippage is zero.", "",
              "Official account and closed-position P&L reconcile within one cent. "
              f"Reconstruction from aggregated fill prices has a ${abs(rounding_gap):.5f} rounding difference. "
              "Source/configuration hashes are unchanged. Prices are ratio-adjusted synthetic series; "
              "these results do not validate actual dated-contract roll P&L or executable profitability.", "",
              "native/ preserves the original engine outputs. Other files record the filled spread trades, "
              "daily equity/leverage reconstruction, bar timing, environment, input/configuration snapshots and hashes.", "",
              "Reproduce into a new directory:", "", "```sh",
              ".venv-statsarb-native/bin/python scripts/backtest_native_gc.py --output-dir data/future/backtest/native_gc_gc2_rerun",
              "```", ""]
    (out/"FINDINGS.md").write_text("\n".join(lines))
    print(pd.DataFrame([native]).to_string(index=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--analyze-only", action="store_true", help="Analyze a completed native run without rerunning it")
    args = parser.parse_args()
    out = args.output_dir.resolve()
    if args.analyze_only:
        analyze(out)
        return
    out.mkdir(parents=True, exist_ok=False)
    os.environ["MPLCONFIGDIR"] = str(out/"matplotlib_cache")
    sys.path.insert(0, str(ROOT))
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        handlers=[logging.FileHandler(out/"run.log"), logging.StreamHandler()])
    # Only the native historical-backtest implementation is imported.
    from src.engine.backtest.single_lag import run_single_lag

    hashes = original_hashes()
    inputs = out/"inputs"
    inputs.mkdir()
    input_hashes = {}
    for symbol in ("GC", "GC2"):
        source = ROOT/"data/future/new_logic_prices"/f"{symbol}_corrected.csv"
        target = inputs/f"{symbol}.csv"
        shutil.copyfile(source, target)
        assert digest(source) == digest(target)
        input_hashes[str(source.relative_to(ROOT))] = digest(source)
    lags_path = ROOT/"src/config/lags_future.json"
    params_path = ROOT/"src/config/backtest_params_future.json"
    lag = json.loads(lags_path.read_text())["Lag2"]
    params = json.loads(params_path.read_text())
    (out/"lags_used.json").write_text(json.dumps({"Lag2":lag}, indent=2)+"\n")
    shutil.copyfile(params_path, out/"params_used.json")
    packages = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions())
    (out/"requirements-installed.txt").write_text("\n".join(packages)+"\n")
    manifest = dict(engine="original run_single_lag / NautilusTrader", initial_cash=1_000_000,
                    python=sys.version, executable=sys.executable,
                    git_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                    parameters=params, lag=lag, input_sha256=input_hashes, original_sha256=hashes,
                    runner_sha256=digest(Path(__file__)), historical_only=True)
    (out/"manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    result = run_single_lag(lag_name="Lag2", assets=lag["Assets"], coint_vec=lag["Coint_Vector"],
                            multipliers=lag["multiple"], params=params, prices_dir=str(inputs),
                            output_dir=str(out/"native"), initial_cash=1_000_000,
                            integer_qty=True, log_price=False)
    if not result or result["equity"].empty:
        raise RuntimeError("Original engine did not produce an equity series")
    (out/"signals.json").write_text(json.dumps(result["signals"], default=str, indent=2)+"\n")
    (out/"native_returned_metrics.json").write_text(json.dumps(result["metrics"], default=str, indent=2)+"\n")
    assert hashes == original_hashes(), "Original strategy/configuration files changed"
    manifest["engine_run_successful"] = True
    manifest["original_sources_and_configs_unchanged"] = True
    (out/"manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    print("Native engine completed successfully:", out)
    analyze(out)


if __name__ == "__main__":
    main()
