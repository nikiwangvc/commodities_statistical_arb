#!/usr/bin/env python
"""Live trading orchestrator — runs all lags in a single OS process.

Crypto branch  : NautilusTrader LiveTradingNode + Hyperliquid adapter.
                 A TWAP tick thread runs alongside the node.
Future branch  : IBAdapter (ib_insync) + asyncio event loop.
                 TWAP tick fires in the main async loop.

Usage
-----
    python src/cli/live_multi.py --type crypto
    python src/cli/live_multi.py --type future
    python src/cli/live_multi.py --type crypto  --live-config src/config/live_crypto.json
    python src/cli/live_multi.py --type future  --live-config src/config/live_future.json

Graceful shutdown
-----------------
Send SIGINT (Ctrl-C) or SIGTERM.  All in-progress TWAP state is already
persisted to SQLite; the stop just prevents new slices from firing.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys

# ── project root ──────────────────────────────────────────────────────────────
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

log = logging.getLogger("live_multi")

from src.runners.crypto.runner import run_crypto
from src.runners.future import run_future
from src.runners.common.base import _load_json


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Live multi-strategy orchestrator.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--type", required=True, choices=["crypto", "future"],
                   help="Universe type.")
    p.add_argument("--live-config", default=None,
                   help="Path to live_<type>.json.  Defaults to src/config/live_<type>.json")
    p.add_argument("--lags-file", default=None,
                   help="Override default lags JSON path.")
    p.add_argument("--params-file", default=None,
                   help="Override the strategy parameter file (default: "
                        "src/config/backtest_params_<type>.json).")
    p.add_argument("--log-level", default="INFO",
                   choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    p.add_argument("--flatten-on-exit", action="store_true",
                   help="Emergency: immediately close all open positions on stop "
                        "instead of preserving state for restart (futures only).")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )

    universe_type = args.type

    live_config_path = args.live_config or os.path.join(
        _PROJECT_ROOT, "src", "config", f"live_{universe_type}.json"
    )
    if not os.path.isfile(live_config_path):
        log.error("Live config not found: %s", live_config_path)
        sys.exit(1)

    lags_file = args.lags_file or os.path.join(
        _PROJECT_ROOT, "src", "config", f"lags_{universe_type}.json"
    )
    if not os.path.isfile(lags_file):
        log.error("Lags file not found: %s", lags_file)
        sys.exit(1)

    live_cfg = _load_json(live_config_path)
    lags_cfg = _load_json(lags_file)

    params_file = args.params_file or os.path.join(
        _PROJECT_ROOT, "src", "config", f"backtest_params_{universe_type}.json"
    )
    params = _load_json(params_file) if os.path.isfile(params_file) else {}

    log.info(
        "Live orchestrator starting: type=%s  lags=%d  config=%s",
        universe_type, len(lags_cfg), live_config_path,
    )

    if universe_type == "crypto":
        run_crypto(lags_cfg, params, live_cfg)
    else:
        run_future(lags_cfg, params, live_cfg, flatten_on_exit=args.flatten_on_exit)


if __name__ == "__main__":
    main()
