"""
CLI: Build ratio- or price-adjusted continuous futures price series from IB TWS.

Roll fires on the FIRST day where ANY of the following conditions is met
(whichever comes earliest):
  1. Calendar gate  : date >= contract_expiry - roll_days  (default 5 days)
  2. Volume crossover: back-contract daily volume > front-contract daily volume

Front and back always roll on the same computed date (atomic roll).

Two BACKWARD back-adjustment methods are supported via --adjust:
  ratio (default)
      Multiplicative BACKWARD: historical OHLC prices are scaled by the
      cumulative price ratio (new/old) at each roll point so the series
      anchors to the CURRENT contract's price level.  Preserves percentage
      returns between contracts and is well-suited to spread / cointegration
      analysis.
  price
      Additive BACKWARD (Panama): the price gap at each roll is ADDED
      cumulatively to historical bars so they rise to meet the current level.

Output files (per symbol) are written to data/future/prices/:
  {SYMBOL}.csv   – front-month continuous
  {SYMBOL}2.csv  – back-month  continuous

TWS (or IB Gateway) must be running and accepting connections before calling
this script.

Port reference
--------------
  7497 – TWS paper trading (default)
  7496 – TWS live trading
  4002 – IB Gateway paper trading
  4001 – IB Gateway live trading

Usage
-----
    # Full universe, ratio-adjusted (default):
    python src/cli/download_futures_continuous_ratio.py

    # Single symbol, price (Panama) adjustment:
    python src/cli/download_futures_continuous_ratio.py \\
        --symbol CL --exchange NYMEX --adjust price

    # 2-year history, live port, roll 3 days before expiry:
    python src/cli/download_futures_continuous_ratio.py \\
        --years 2 --port 7496 --roll-days 3

    # Force re-download of all cached contracts:
    python src/cli/download_futures_continuous_ratio.py --force
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Path bootstrap – allows running without package installation
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ib_insync import IB                              # noqa: E402
from brokers.ib.continuous import make_continuous_ratio      # noqa: E402

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PRICE_DIR   = ROOT / "data" / "future" / "prices"
TMP_DIR     = ROOT / "data" / "tmp"
CONFIG_PATH = ROOT / "src" / "config" / "universe_future.json"

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Build back-adjusted continuous futures series for the entire "
            "universe_future.json universe (or a single symbol).  "
            "Outputs {SYM}.csv (front) and {SYM}2.csv (back) per symbol.\n\n"
            "Roll fires when ANY ONE of these conditions is met first:\n"
            "  1. Calendar gate   : date >= expiry - roll_days\n"
            "  2. Volume crossover: back volume > front volume"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument(
        "--symbol", default=None, metavar="SYM",
        help=(
            "Single futures root symbol, e.g. CL, ES, GC.  "
            "When omitted the full universe_future.json is processed."
        ),
    )
    p.add_argument(
        "--exchange", default=None, metavar="EXCH",
        help="Exchange for --symbol (required when --symbol is given).",
    )
    p.add_argument(
        "--years", type=int, default=4, metavar="N",
        help="Years of history to build (default: %(default)s).",
    )
    p.add_argument(
        "--adjust", choices=["ratio", "price"], default="ratio",
        metavar="METHOD",
        help=(
            "BACKWARD back-adjustment method.  "
            "'ratio' (default): multiplicative BACKWARD – scales historical prices by "
            "the cumulative ratio (new/old) so the series anchors to the current price level.  "
            "'price': additive BACKWARD / Panama – adds the price gap at each roll."
        ),
    )
    p.add_argument(
        "--roll-days", type=int, default=5, metavar="D",
        help=(
            "Calendar-gate offset: roll no later than this many days before "
            "expiry.  A volume crossover can trigger an earlier roll "
            "(default: %(default)s)."
        ),
    )
    p.add_argument(
        "--duration", default="6 M", metavar="DUR",
        help=(
            "IB duration string for each individual contract download "
            "(e.g. '6 M', '4 M', '1 Y').  Increase for quarterly symbols "
            "(default: '%(default)s')."
        ),
    )
    p.add_argument(
        "--host", default="127.0.0.1",
        help="TWS / IB Gateway hostname or IP (default: %(default)s).",
    )
    p.add_argument(
        "--port", type=int, default=7497,
        help=(
            "TWS port: 7497 paper (default), 7496 live; "
            "Gateway: 4002 paper, 4001 live."
        ),
    )
    p.add_argument(
        "--client-id", type=int, default=3, metavar="ID",
        help="IB client ID – must differ from other active connections (default: %(default)s).",
    )
    p.add_argument(
        "--force", action="store_true",
        help=(
            "Overwrite existing output CSVs and re-download all cached "
            "per-contract files (default: skip symbols whose output files exist)."
        ),
    )
    p.add_argument(
        "--no-cache", action="store_true",
        help="Disable disk caching of per-contract data (no writes to data/tmp/).",
    )
    return p.parse_args()


# ---------------------------------------------------------------------------
# Universe loading
# ---------------------------------------------------------------------------

def _load_universe(args: argparse.Namespace) -> list[tuple[str, str]]:
    """
    Return a deduplicated list of (symbol, exchange) tuples.

    When --symbol is provided it is used directly.
    Otherwise universe_future.json is read.
    """
    if args.symbol:
        if not args.exchange:
            logger.error("--exchange is required when --symbol is given.")
            sys.exit(1)
        return [(args.symbol.upper(), args.exchange.upper())]

    with open(CONFIG_PATH, "r") as fh:
        universe = json.load(fh)

    entries: list = []
    if isinstance(universe, dict):
        for v in universe.values():
            if isinstance(v, list):
                entries.extend(v)
    elif isinstance(universe, list):
        entries = universe

    seen: set = set()
    symbols: list[tuple[str, str]] = []
    for entry in entries:
        if isinstance(entry, dict) and "symbol" in entry:
            sym  = entry["symbol"].upper()
            exch = entry.get("exchange", "SMART").upper()
        elif isinstance(entry, str):
            sym  = entry.upper()
            exch = "SMART"
        else:
            continue
        if sym not in seen:
            seen.add(sym)
            symbols.append((sym, exch))

    return symbols


# ---------------------------------------------------------------------------
# Per-symbol builder
# ---------------------------------------------------------------------------

def _build_symbol(
    ib: IB,
    sym: str,
    exchange: str,
    args: argparse.Namespace,
) -> bool:
    """
    Build and save continuous series for one symbol.
    Returns True on success, False on failure/skip.
    """
    front_path = PRICE_DIR / f"{sym}.csv"
    back_path  = PRICE_DIR / f"{sym}2.csv"

    # Skip if both output files already exist and --force not set
    if front_path.exists() and back_path.exists() and not args.force:
        logger.info("[SKIP] %s: output files already exist", sym)
        return True

    tmp_dir = None if args.no_cache else (TMP_DIR / sym)
    if tmp_dir is not None:
        tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        logger.info(
            "Building %d-year continuous %s on %s  "
            "(adjust=%s, roll_days=%d) ...",
            args.years, sym, exchange, args.adjust, args.roll_days,
        )
        front_df, back_df = make_continuous_ratio(
            ib,
            symbol=sym,
            exchange=exchange,
            years=args.years,
            roll_days=args.roll_days,
            tmp_dir=tmp_dir,
            force=args.force,
            duration_str=args.duration,
            method=args.adjust,
        )
    except Exception as exc:
        logger.warning("[FAIL] %s: %s", sym, exc)
        return False

    if front_df.empty or back_df.empty:
        logger.warning("[FAIL] %s: empty series returned – skipping write.", sym)
        return False

    front_df.to_csv(front_path, index=False)
    back_df.to_csv(back_path,   index=False)

    logger.info(
        "[OK]  %-8s  front→ %-14s %d bars  back→ %-15s %d bars",
        sym,
        front_path.name, len(front_df),
        back_path.name,  len(back_df),
    )
    return True


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    args = _parse_args()

    PRICE_DIR.mkdir(parents=True, exist_ok=True)

    symbols = _load_universe(args)

    # ---- Connect --------------------------------------------------------
    logger.info(
        "Connecting to IB TWS at %s:%d  (clientId=%d) ...",
        args.host, args.port, args.client_id,
    )
    ib = IB()
    try:
        ib.connect(args.host, args.port, clientId=args.client_id)
    except Exception as exc:
        logger.error("Connection failed: %s", exc)
        sys.exit(1)

    print(
        f"\nBuilding {len(symbols)} symbol(s) "
        f"({args.years}-year lookback, adjust={args.adjust}, roll_days={args.roll_days}) "
        f"→ {PRICE_DIR}\n" + "=" * 70
    )

    ok_count = 0
    failed: list[str] = []

    try:
        for sym, exchange in symbols:
            success = _build_symbol(ib, sym, exchange, args)
            if success:
                ok_count += 1
            else:
                failed.append(sym)
    finally:
        try:
            ib.disconnect()
        except Exception:
            pass
        logger.info("Disconnected from TWS.")

    print("\n" + "=" * 70)
    print(f"Completed : {ok_count} / {len(symbols)} symbols saved")
    if failed:
        print(f"Failed    : {', '.join(failed)}")


if __name__ == "__main__":
    main()
