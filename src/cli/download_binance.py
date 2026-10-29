"""
CLI: Download USDT-perpetual daily OHLCV from Binance and save to data/prices/.

Reads universe_crypto.json, fetches BTCUSDT / ETHUSDT … klines from the
Binance Futures public REST API (no API key required), and writes one CSV
per symbol to data/prices/:

    {SYMBOL}.csv  –  columns: Date, Open, High, Low, Close, Volume

Usage
-----
    python src/cli/download_binance.py               # 3-year default
    python src/cli/download_binance.py --years 2
    python src/cli/download_binance.py --universe universe_crypto.json
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd
import requests

# ---------------------------------------------------------------------------
# Workspace path bootstrap
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
PRICE_DIR  = ROOT / "data" / "crypto" / "prices"
CONFIG_DIR = ROOT / "src" / "config"

# ---------------------------------------------------------------------------
# Binance Futures REST constants
# ---------------------------------------------------------------------------
_BASE_URL  = "https://fapi.binance.com"
_KLINE_EP  = "/fapi/v1/klines"
_INTERVAL  = "1d"
_PAGE_SIZE = 1000   # max rows per request
_COLUMNS   = ["Date", "Open", "High", "Low", "Close", "Volume",
              "CloseTime", "QuoteVol", "Trades",
              "TakerBaseVol", "TakerQuoteVol", "Ignore"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fetch_klines(symbol: str, start_ms: int, end_ms: int) -> pd.DataFrame:
    """Paginate through Binance klines; return a tidy DataFrame."""
    rows: list = []
    cursor = start_ms

    session = requests.Session()
    while cursor < end_ms:
        params = {
            "symbol":    symbol,
            "interval":  _INTERVAL,
            "startTime": cursor,
            "endTime":   end_ms,
            "limit":     _PAGE_SIZE,
        }
        resp = session.get(_BASE_URL + _KLINE_EP, params=params, timeout=15)
        resp.raise_for_status()
        page = resp.json()
        if not page:
            break
        rows.extend(page)
        last_open_ms = page[-1][0]
        if len(page) < _PAGE_SIZE:
            break
        cursor = last_open_ms + 1   # advance past the last candle
        time.sleep(0.1)             # stay well within rate limits

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows, columns=_COLUMNS)
    df["Date"] = pd.to_datetime(df["Date"], unit="ms", utc=True).dt.normalize()
    df = df[["Date", "Open", "High", "Low", "Close", "Volume"]]
    for col in ["Open", "High", "Low", "Close", "Volume"]:
        df[col] = pd.to_numeric(df[col])
    df = df.drop_duplicates("Date").set_index("Date").sort_index()
    return df


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Download Binance USDT-perp daily klines and write CSVs to data/prices/."
        )
    )
    parser.add_argument(
        "--years",
        type=int,
        default=3,
        metavar="N",
        help="Years of history to download (default: 3)",
    )
    parser.add_argument(
        "--universe",
        type=str,
        default="universe_crypto.json",
        metavar="FILE",
        help="Universe JSON filename inside src/config/ (default: universe_crypto.json)",
    )
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    args = _parse_args()

    config_path = CONFIG_DIR / args.universe
    if not config_path.exists():
        print(f"[ERROR] Universe file not found: {config_path}")
        sys.exit(1)

    with open(config_path, "r") as fh:
        universe = json.load(fh)

    PRICE_DIR.mkdir(parents=True, exist_ok=True)

    # Support both old format (dict of lists) and new format (list of objects)
    raw_tokens: list = []
    if isinstance(universe, dict):
        for ts in universe.values():
            if isinstance(ts, list):
                raw_tokens.extend(ts)
    elif isinstance(universe, list):
        for item in universe:
            if isinstance(item, str):
                raw_tokens.append(item)
            elif isinstance(item, dict) and "symbol" in item:
                raw_tokens.append(item["symbol"])

    # Deduplicate while preserving order (case-insensitive)
    tokens: list = []
    seen = set()
    for t in raw_tokens:
        if not isinstance(t, str):
            continue
        key = t.upper()
        if key in seen:
            continue
        seen.add(key)
        tokens.append(t)
    now      = datetime.now(timezone.utc)
    start_dt = now - timedelta(days=args.years * 365)
    start_ms = int(start_dt.timestamp() * 1000)
    end_ms   = int(now.timestamp() * 1000)

    print(
        f"\nDownloading {len(tokens)} USDT-perp symbols "
        f"({args.years}-year lookback) from Binance\n"
        + "=" * 60
    )

    ok_count = 0
    skipped: list = []

    for token in tokens:
        binance_symbol = token.upper() + "USDT"
        out_path = PRICE_DIR / f"{token.upper()}.csv"

        if out_path.exists():
            print(f"  [SKIP] {token}: already exists")
            ok_count += 1
            continue

        try:
            df = _fetch_klines(binance_symbol, start_ms, end_ms)
        except requests.HTTPError as exc:
            print(f"  [FAIL] {token}: HTTP {exc.response.status_code}")
            skipped.append(token)
            continue
        except Exception as exc:  # noqa: BLE001
            print(f"  [FAIL] {token}: {exc}")
            skipped.append(token)
            continue

        if df.empty:
            print(f"  [FAIL] {token}: no data returned")
            skipped.append(token)
            continue

        df.to_csv(out_path)
        print(f"  [OK]  {token}: {len(df):4d} rows  →  {token.upper()}.csv")
        ok_count += 1

    print("\n" + "=" * 60)
    print(f"Completed: {ok_count} saved, {len(skipped)} failed")
    if skipped:
        print(f"Failed   : {', '.join(skipped)}")


if __name__ == "__main__":
    main()
