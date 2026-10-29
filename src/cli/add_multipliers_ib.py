"""
CLI: Query Interactive Brokers for contract multipliers and update JSON configs.

Reads `src/config/universe_future.json`, queries TWS for each symbol's
contract multiplier (skipping entries that already have `multiplier`), writes
the updated universe file back. Then reads `src/config/lags_<type>.json` and
adds a `multiple` field to each lag with multipliers matched from the
universe entries (falls back to 1.0).

Usage:
    python src/cli/add_multipliers_ib.py --host 127.0.0.1 --port 7497
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

# workspace bootstrap
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ib_insync import IB, ContFuture  # type: ignore


CONFIG_UNIVERSE = ROOT / "src" / "config" / "universe_future.json"
CONFIG_LAGS_TMPL = ROOT / "src" / "config" / "lags_{type}.json"

_REQUEST_PAUSE_SECS = 0.6


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Query IB for multipliers and update JSONs")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=7497)
    p.add_argument("--client-id", type=int, default=2)
    p.add_argument("--universe-file", default=str(CONFIG_UNIVERSE))
    p.add_argument("--lags-file", default=str(CONFIG_LAGS_TMPL).replace("{type}", "future"))
    p.add_argument("--force", action="store_true", help="Overwrite existing multiplier values")
    return p.parse_args()


def _fetch_multiplier(ib: IB, symbol: str, exchange: str) -> float | None:
    contract = ContFuture(symbol, exchange, "USD")
    try:
        # Request contract details — multiplier often present on the contract
        details = ib.reqContractDetails(contract)
    except Exception as exc:
        print(f"  [WARN] reqContractDetails failed for {symbol}: {exc}")
        return None

    if not details:
        print(f"  [WARN] No contract details for {symbol}")
        return None

    # Take the first match
    cd = details[0]
    # multiplier may be present on cd.contract.multiplier or cd.multiplier
    mult_raw = None
    try:
        mult_raw = getattr(cd.contract, "multiplier", None)
    except Exception:
        mult_raw = None
    if not mult_raw:
        mult_raw = getattr(cd, "multiplier", None)

    if mult_raw is None:
        return None

    # convert to float/int if possible
    try:
        if isinstance(mult_raw, str) and mult_raw.isdigit():
            return int(mult_raw)
        return float(mult_raw)
    except Exception:
        try:
            return float(str(mult_raw))
        except Exception:
            return None


def main() -> None:
    args = _parse_args()

    uni_path = Path(args.universe_file)
    lags_path = Path(args.lags_file)

    with open(uni_path, "r", encoding="utf-8") as fh:
        universe = json.load(fh)

    # connect to IB
    ib = IB()
    try:
        print(f"Connecting to IB {args.host}:{args.port} ...")
        ib.connect(args.host, args.port, clientId=args.client_id)
    except Exception as exc:
        print(f"[ERROR] Could not connect to TWS: {exc}")
        return

    updated = False
    try:
        for i, entry in enumerate(universe):
            if not isinstance(entry, dict) or "symbol" not in entry:
                continue
            if "multiplier" in entry and not args.force:
                print(f"[{i}] {entry.get('symbol')}: multiplier present, skipping")
                continue

            sym = entry["symbol"]
            exch = entry.get("exchange", "SMART")
            print(f"Fetching multiplier for {sym} ({exch}) ...", end=" ")
            mult = _fetch_multiplier(ib, sym, exch)
            time.sleep(_REQUEST_PAUSE_SECS)
            if mult is None:
                print("[WARN] not found, defaulting to 1.0")
                mult = 1.0
            else:
                print(f"{mult}")

            entry["multiplier"] = mult
            updated = True

    finally:
        ib.disconnect()

    if updated:
        with open(uni_path, "w", encoding="utf-8") as fh:
            json.dump(universe, fh, indent=4, sort_keys=False)
        print(f"Updated universe file: {uni_path}")
    else:
        print("No changes to universe file.")
    # Done — this script no longer updates lags JSON files.
    return


if __name__ == "__main__":
    main()
