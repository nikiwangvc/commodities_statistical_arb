#!/usr/bin/env python
"""CLI entry-point for the NautilusTrader WFA backtester.

Usage
-----
python src/cli/backtest.py --type crypto
python src/cli/backtest.py --type future
python src/cli/backtest.py --type crypto --params-file src/config/backtest_params.json

Options
-------
--type            crypto | future                      (default: crypto)
--cash            Starting capital per lag in USD      (default: 100 000)
--params-file     Path to backtest_params.json         (default: src/config/backtest_params.json)
                  (in_sample and out_of_sample are read from this file)
--output-dir      Root directory for output files      (default: data/<type>/backtest/<timestamp>)
--lags-file       Override default lags JSON path
--log-level       DEBUG | INFO | WARNING | ERROR       (default: INFO)
"""
from __future__ import annotations

import argparse
import json
import logging
import pandas as pd
import os
import sys
from datetime import datetime

# ── ensure project root is in sys.path ────────────────────────────────────────
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from src.engine.backtest.engine import run_wfa_backtest


# ─────────────────────────────────────────────────────────── argument parser ──

def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="NautilusTrader WFA Backtester — Walk-Forward Analysis",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    parser.add_argument(
        "--type",
        default="crypto",
        choices=["crypto", "future"],
        help="Universe type; selects prices directory and lags JSON.",
    )
    parser.add_argument(
        "--cash",
        type=float,
        default=1_000_000.0,
        help="Starting capital (USD) per lag.",
    )
    parser.add_argument(
        "--params-file",
        default=None,
        help="Path to backtest_params.json. If omitted uses src/config/backtest_params_<type>.json",
    )
    parser.add_argument(
        "--lags-file",
        default=None,
        help=(
            "Override the lags JSON. "
            "Default: src/config/lags_<type>.json"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help=(
            "Root output directory. "
            "Default: data/<type>/backtest/<timestamp>"
        ),
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    return parser.parse_args(argv)


# ──────────────────────────────────────────────────────────────────── main ──

def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)

    logging.basicConfig(
        level   = getattr(logging, args.log_level),
        format  = "%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt = "%H:%M:%S",
    )
    log = logging.getLogger("backtest")

    # ── resolve paths ──────────────────────────────────────────────────────
    universe_type = args.type

    prices_dir = os.path.join(_PROJECT_ROOT, "data", universe_type, "prices")
    if not os.path.isdir(prices_dir):
        log.error("Prices directory not found: %s", prices_dir)
        sys.exit(1)

    lags_file = args.lags_file or os.path.join(
        _PROJECT_ROOT, "src", "config", f"lags_{universe_type}.json"
    )
    if not os.path.isfile(lags_file):
        log.error("Lags file not found: %s", lags_file)
        sys.exit(1)

    if args.params_file:
        params_file = os.path.join(_PROJECT_ROOT, args.params_file) \
            if not os.path.isabs(args.params_file) else args.params_file
    else:
        params_file = os.path.join(_PROJECT_ROOT, "src", "config", f"backtest_params_{universe_type}.json")

    if not os.path.isfile(params_file):
        log.error("Params file not found: %s", params_file)
        sys.exit(1)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = args.output_dir or os.path.join(
        _PROJECT_ROOT, "data", universe_type, "backtest", timestamp
    )

    # ── load JSON configs ──────────────────────────────────────────────────
    with open(lags_file, "r", encoding="utf-8") as fh:
        lags_cfg: dict = json.load(fh)

    with open(params_file, "r", encoding="utf-8") as fh:
        params: dict = json.load(fh)

    # Ensure each lag has a `multiple` list of multipliers.
    if universe_type == "future":
        uni_file = os.path.join(_PROJECT_ROOT, "src", "config", "universe_future.json")
        uni_map: dict = {}
        if os.path.isfile(uni_file):
            try:
                with open(uni_file, "r", encoding="utf-8") as uf:
                    raw_uni = json.load(uf)
                # raw_uni may be list or dict
                if isinstance(raw_uni, list):
                    for e in raw_uni:
                        if isinstance(e, dict) and "symbol" in e:
                            uni_map[e["symbol"]] = float(e.get("multiplier", 1.0))
                        elif isinstance(e, str):
                            uni_map[e] = 1.0
                elif isinstance(raw_uni, dict):
                    for _, entries in raw_uni.items():
                        for e in entries:
                            if isinstance(e, dict) and "symbol" in e:
                                uni_map[e["symbol"]] = float(e.get("multiplier", 1.0))
                            elif isinstance(e, str):
                                uni_map[e] = 1.0
            except Exception:
                uni_map = {}

        def _lookup_multiplier(asset: str) -> float:
            if asset in uni_map:
                return float(uni_map[asset])
            base = asset.rstrip("0123456789")
            if base and base in uni_map:
                return float(uni_map[base])
            return 1.0

        for lag_name, lag_data in lags_cfg.items():
            assets = lag_data.get("Assets", [])
            lag_data["multiple"] = [_lookup_multiplier(a) for a in assets]
    else:
        # crypto: multipliers are always 1.0
        for lag_name, lag_data in lags_cfg.items():
            assets = lag_data.get("Assets", [])
            lag_data["multiple"] = [1.0 for _ in assets]

    log.info(
        "Starting WFA backtest  type=%s  IS=%d  OOS=%d  lags=%d  cash=%.0f",
        universe_type,
        int(params.get("in_sample", 500)),
        int(params.get("out_of_sample", 50)),
        len(lags_cfg), args.cash,
    )
    log.info("Output  → %s", output_dir)

    # ── run ────────────────────────────────────────────────────────────────
    result = run_wfa_backtest(
        lags_cfg     = lags_cfg,
        params       = params,
        prices_dir   = prices_dir,
        output_dir   = output_dir,
        initial_cash = args.cash,
        integer_qty  = True if universe_type == "future" else False,
        log_price    = False,
    )


    # ── summary table ──────────────────────────────────────────────────────
    run_dir = result.get("run_dir", output_dir)
    metrics = result.get("all_metrics", [])
    # Sort metrics by Sharpe (descending) so best-performing lags appear first
    try:
        metrics = sorted(
            metrics,
            key=lambda x: x.get("sharpe", float("-inf")),
            reverse=True,
        )
    except Exception:
        pass

    print("\n" + "=" * 60)
    print(f"  Run directory : {run_dir}")
    print(f"  Lags tested   : {len(metrics)}")
    print("=" * 60)

    for m in metrics:
        name      = m.get("lag_name", "?")
        assets    = m.get("assets",   "")
        sharpe    = m.get("sharpe",   float("nan"))
        cagr      = m.get("cagr",     float("nan"))
        mdd       = m.get("max_drawdown", float("nan"))
        ntrades   = m.get("n_trades", 0)
        wr        = m.get("win_rate", float("nan"))
        total_ret = m.get("total_return", float("nan"))
        avg_hold  = m.get("avg_holding_days", float("nan"))
        print(
            f"  {name:10s} {assets:10s}  "
            f"APY={cagr*100:+6.1f}%  TotalRet={total_ret*100:+6.1f}%  "
            f"Sharpe={sharpe:5.2f}  MaxDD={mdd*100:5.1f}%  "
            f"Trades={ntrades:3d}  WinRate={wr*100:.0f}%  AvgHold={avg_hold:.1f}d"
        )
    print("=" * 60 + "\n")

    # ── update lags JSON file ordering by Sharpe ratio (best first)
    try:
        ordered_lags: dict = {}
        for m in metrics:
            ln = m.get("lag_name")
            if ln and ln in lags_cfg and ln not in ordered_lags:
                ordered_lags[ln] = lags_cfg[ln]
        # append any remaining lags that weren't in metrics
        for k, v in lags_cfg.items():
            if k not in ordered_lags:
                ordered_lags[k] = v

        # write a small backup of the original lags file if possible
        backup_file = None
        try:
            backup_file = lags_file + ".bak"
            with open(lags_file, "r", encoding="utf-8") as _fh:
                _orig = _fh.read()
            with open(backup_file, "w", encoding="utf-8") as _bf:
                _bf.write(_orig)
        except Exception:
            backup_file = None

        with open(lags_file, "w", encoding="utf-8") as fh:
            json.dump(ordered_lags, fh, indent=4, ensure_ascii=False)

        if backup_file:
            log.info("Updated lags file (sorted by sharpe): %s (backup: %s)", lags_file, backup_file)
        else:
            log.info("Updated lags file (sorted by sharpe): %s", lags_file)
    except Exception:
        log.exception("Failed to update lags file: %s", lags_file)

    log.info("Done.  All output written to: %s", run_dir)


if __name__ == "__main__":
    main()
