"""Quote or download gold data; this utility has no broker or order API.

Run without --download for a cost estimate only. Downloaded raw CSVs are
gzip-compressed locally. The API key is read privately from .env/environment.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
API = "https://hist.databento.com/v0/"


def load_key() -> str:
    key = os.environ.get("DATABENTO_API_KEY", "").strip()
    env_file = ROOT / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text().splitlines():
            line = line.strip().removeprefix("export ")
            if line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name.strip() == "DATABENTO_API_KEY":
                key = value.strip().strip("\"'")
    if not key.startswith("db-"):
        raise RuntimeError("Configure DATABENTO_API_KEY locally before requesting data.")
    return key


def open_request(key: str, endpoint: str, params: dict):
    auth = base64.b64encode((key + ":").encode()).decode()
    request = urllib.request.Request(
        API + endpoint,
        data=urllib.parse.urlencode(params).encode(),
        headers={
            "Authorization": "Basic " + auth,
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "statsarb-gold-research",
        },
    )
    try:
        return urllib.request.urlopen(request, timeout=120)
    except urllib.error.HTTPError as exc:
        # Do not echo response bodies or request headers containing credentials.
        raise RuntimeError(f"Databento returned HTTP {exc.code} for {endpoint}.") from None
    except urllib.error.URLError:
        raise RuntimeError(f"Could not connect to Databento for {endpoint}.") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Explicitly authorize metered data requests")
    parser.add_argument("--max-cost-usd", type=float, default=2.0)
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end-exclusive", default="2026-04-11")
    args = parser.parse_args()
    start = dt.date.fromisoformat(args.start)
    end = dt.date.fromisoformat(args.end_exclusive)
    if start >= end or not math.isfinite(args.max_cost_usd) or args.max_cost_usd <= 0:
        parser.error("Use a positive budget and a start date before the exclusive end.")
    key = load_key()
    params = {
        "dataset": "GLBX.MDP3", "symbols": "GC.FUT", "stype_in": "parent",
        "start": f"{start}T00:00:00Z", "end": f"{end}T00:00:00Z",
    }
    raw_dir = ROOT / "data/future/raw/databento_gold"
    metadata_dir = ROOT / "data/future/metadata"
    raw_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = metadata_dir / "databento_gc_download_receipt.json"
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())
        if receipt["request"] != params:
            raise RuntimeError("Existing download uses different dates; preserve it in a separate directory.")
    else:
        receipt = {
            "request": params, "source": "Databento GLBX.MDP3",
            "bar_definition": "UTC-day electronic trade OHLCV; not IB regular-session bars or official settlements",
            "price_units": "USD per troy ounce", "account_credit_balance_verified": False,
            "actual_charge_verified": False, "downloads": {},
        }
    quotes = {}
    for schema in ("definition", "ohlcv-1d"):
        with open_request(key, "metadata.get_cost", {**params, "schema": schema}) as response:
            quotes[schema] = float(json.load(response))
        if not math.isfinite(quotes[schema]) or quotes[schema] < 0:
            raise RuntimeError("Invalid cost estimate; no market data requested.")
    total = sum(quotes.values())
    print(json.dumps({"cost_estimates_usd": quotes, "total_usd": total, "max_usd": args.max_cost_usd}), flush=True)
    if total > args.max_cost_usd:
        raise RuntimeError("Quoted total exceeds the budget; no market data requested.")
    if not args.download:
        print("Estimate only. No historical price or definition data downloaded.")
        return

    for schema in ("definition", "ohlcv-1d"):
        destination = raw_dir / f"{schema}_{start}_{end}.csv.gz"
        if destination.exists():
            record = receipt["downloads"].get(schema)
            digest = hashlib.sha256(destination.read_bytes()).hexdigest()
            if not record or record["sha256_compressed"] != digest:
                raise RuntimeError("Existing raw file does not match its receipt; no repeat download attempted.")
            print(f"Reusing verified {schema} download.", flush=True)
            continue
        partial = destination.with_suffix(destination.suffix + ".part")
        if partial.exists():
            raise RuntimeError("A partial download exists. Review it before authorizing another metered request.")
        request_params = {
            **params, "schema": schema, "encoding": "csv", "compression": "none",
            "stype_out": "instrument_id", "pretty_px": "true", "pretty_ts": "true",
        }
        print(f"Downloading {schema}; estimated USD {quotes[schema]:.6f}.", flush=True)
        byte_count = 0
        with open_request(key, "timeseries.get_range", request_params) as response:
            with gzip.open(partial, "wb", compresslevel=1) as output:
                while block := response.read(1024 * 1024):
                    output.write(block)
                    byte_count += len(block)
        partial.rename(destination)
        receipt["downloads"][schema] = {
            "path": str(destination.relative_to(ROOT)), "uncompressed_csv_bytes": byte_count,
            "sha256_compressed": hashlib.sha256(destination.read_bytes()).hexdigest(),
            "quoted_cost_usd": quotes[schema],
            "completed_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        receipt_path.write_text(json.dumps(receipt, indent=2) + "\n")
        print(f"Saved {destination.relative_to(ROOT)} ({byte_count:,} CSV bytes).", flush=True)
    print("Raw daily data downloaded. No trading code or order API was used.")


if __name__ == "__main__":
    main()
