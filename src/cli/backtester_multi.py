#!/usr/bin/env python
"""Multi-strategy portfolio / parallel backtester.

Two modes
---------
portfolio (default)
    Single BacktestEngine with all lags as simultaneous strategies that share
    one account.  Produces a true portfolio equity curve and drawdown metrics.

        python src/cli/backtester_multi.py --type crypto
        python src/cli/backtester_multi.py --type future --cash 1000000

parallel
    Runs each lag in a separate OS process (original behaviour).  Useful for
    debugging a single lag in isolation; produces per-lag outputs only.

        python src/cli/backtester_multi.py --type crypto --mode parallel --parallel 4

Options
-------
--type          crypto | future                        (default: crypto)
--mode          portfolio | parallel                   (default: portfolio)
--parallel      Worker processes (parallel mode only)  (default: 4)
--cash          Capital in USD                         (default: 1 000 000)
                  portfolio mode: total budget shared by all strategies
                  parallel mode:  per-lag budget
--params-file   Path to backtest_params_<type>.json
--lags-file     Override default lags JSON path
--output-dir    Root directory for run outputs
--log-level     DEBUG | INFO | WARNING | ERROR         (default: INFO)
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import logging
import os
import sys
from datetime import datetime
from typing import Any

import pandas as pd

# ── ensure project root is in sys.path ────────────────────────────────────────
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

log = logging.getLogger("backtester_multi")


# ─────────────────────────────────────────────────────────── argument parser ──

def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Portfolio / parallel WFA backtester.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--type", default="crypto", choices=["crypto", "future"],
                   help="Universe type; selects prices directory and lags JSON.")
    p.add_argument("--mode", default="portfolio", choices=["portfolio", "parallel"],
                   help="portfolio: one engine, all lags together (default). "
                        "parallel: separate engine per lag (per-OS-process).")
    p.add_argument("--parallel", type=int, default=4, metavar="N",
                   help="Worker processes (parallel mode only).")
    p.add_argument("--cash", type=float, default=1_000_000.0,
                   help="Capital in USD. "
                        "Portfolio mode: total portfolio budget. "
                        "Parallel mode: per-lag budget.")
    p.add_argument("--params-file", default=None,
                   help="Path to backtest_params JSON. "
                        "Defaults to src/config/backtest_params_<type>.json")
    p.add_argument("--lags-file", default=None,
                   help="Path to lags JSON. Defaults to src/config/lags_<type>.json")
    p.add_argument("--output-dir", default=None,
                   help="Root output directory. "
                        "Defaults to data/<type>/backtest/<timestamp>")
    p.add_argument("--log-level", default="INFO",
                   choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return p.parse_args(argv)


# ─────────────────────────────────── per-process worker (parallel mode only) ──

def _run_lag_worker(kwargs: dict) -> dict[str, Any]:
    """Top-level picklable function for ProcessPoolExecutor workers."""
    if _PROJECT_ROOT not in sys.path:
        sys.path.insert(0, _PROJECT_ROOT)
    from src.engine.backtest.engine import run_single_lag as _rsl
    return _rsl(**kwargs)


# ──────────────────────────────────────────────────────────────────── main ──

def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )

    universe_type = args.type
    integer_qty   = universe_type == "future"

    # ── resolve paths ──────────────────────────────────────────────────────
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

    params_file = args.params_file or os.path.join(
        _PROJECT_ROOT, "src", "config", f"backtest_params_{universe_type}.json"
    )
    if not os.path.isfile(params_file):
        log.error("Params file not found: %s", params_file)
        sys.exit(1)

    output_dir = args.output_dir or os.path.join(
        _PROJECT_ROOT, "data", universe_type, "backtest",
        datetime.now().strftime("%Y%m%d_%H%M%S"),
    )
    os.makedirs(output_dir, exist_ok=True)

    with open(lags_file, encoding="utf-8") as f:
        lags_cfg: dict = json.load(f)
    with open(params_file, encoding="utf-8") as f:
        params: dict = json.load(f)

    log.info(
        "Mode=%s  type=%s  lags=%d  cash=%.0f",
        args.mode, universe_type, len(lags_cfg), args.cash,
    )
    log.info("Output: %s", output_dir)

    # ══════════════════════════════════════════ PORTFOLIO MODE ══
    if args.mode == "portfolio":
        from src.engine.backtest.engine import run_portfolio_backtest

        result = run_portfolio_backtest(
            lags_cfg     = lags_cfg,
            params       = params,
            prices_dir   = prices_dir,
            output_dir   = output_dir,
            initial_cash = args.cash,
            integer_qty  = integer_qty,
            log_price    = False,
        )

        if not result:
            log.error("Portfolio backtest produced no output.")
            sys.exit(1)

        m = result["metrics"]
        log.info(
            "Portfolio result:  sharpe=%.3f  cagr=%.2f%%  max_dd=%.2f%%  "
            "n_days=%d  strategies=%d",
            m.get("sharpe",       float("nan")),
            m.get("cagr",         float("nan")) * 100,
            m.get("max_drawdown", float("nan")) * 100,
            m.get("n_days",       0),
            m.get("n_lags",       0),
        )
        return

    # ══════════════════════════════════════════ PARALLEL MODE ══
    from src.engine.backtest.engine import run_single_lag

    lag_kwargs_list: list[dict] = []
    for lag_name, lag_data in lags_cfg.items():
        assets      = lag_data.get("Assets", [])
        coint_vec   = lag_data.get("Coint_Vector", [1.0, -1.0])
        multipliers = lag_data.get("multiple", [1.0, 1.0])
        while len(multipliers) < 2:
            multipliers.append(1.0)

        lag_kwargs_list.append(dict(
            lag_name     = lag_name,
            assets       = assets,
            coint_vec    = coint_vec,
            multipliers  = multipliers,
            params       = params,
            prices_dir   = prices_dir,
            output_dir   = os.path.join(output_dir, lag_name),
            initial_cash = args.cash,
            integer_qty  = integer_qty,
            log_price    = False,
        ))

    all_metrics: list[dict] = []
    failed:      list[str]  = []

    if args.parallel <= 1:
        for kw in lag_kwargs_list:
            result = run_single_lag(**kw)
            _collect(result, kw["lag_name"], all_metrics, failed)
    else:
        with concurrent.futures.ProcessPoolExecutor(
            max_workers=args.parallel
        ) as pool:
            future_map = {
                pool.submit(_run_lag_worker, kw): kw["lag_name"]
                for kw in lag_kwargs_list
            }
            for fut in concurrent.futures.as_completed(future_map):
                lag_name = future_map[fut]
                try:
                    result = fut.result()
                except Exception as exc:
                    log.error("Lag %s raised: %s", lag_name, exc)
                    failed.append(lag_name)
                    continue
                _collect(result, lag_name, all_metrics, failed)

    if all_metrics:
        summary_df = pd.DataFrame(all_metrics)
        # Sort summary by Sharpe (descending) so best lags are shown first
        if "sharpe" in summary_df.columns:
            summary_df = summary_df.sort_values(
                by="sharpe", ascending=False, na_position="last"
            )
        csv_path = os.path.join(output_dir, "summary.csv")
        summary_df.to_csv(csv_path, index=False)
        summary_df.to_json(
            os.path.join(output_dir, "summary.json"),
            orient="records", indent=2, default_handler=str,
        )
        log.info("Summary saved: %s", csv_path)

    log.info("Done: %d succeeded, %d failed.", len(all_metrics), len(failed))
    if failed:
        log.warning("Failed lags: %s", ", ".join(failed))


def _collect(
    result: dict,
    lag_name: str,
    all_metrics: list[dict],
    failed: list[str],
) -> None:
    if result and result.get("metrics"):
        all_metrics.append(result["metrics"])
        log.info("  ✓ %s", lag_name)
    else:
        log.warning("  ✗ %s — no result", lag_name)
        failed.append(lag_name)


if __name__ == "__main__":
    main()
