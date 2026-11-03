"""Quote missing commodity data, then download an explicitly approved plan.

Quote: python3 -B scripts/download_databento_commodities.py --symbols KE SF
Download: --download --plan PATH --max-cost-usd CAP --build
Default calls only free metadata endpoints. No broker/order API is used.
Python 3.14 supplies compression; the offline builder needs pandas/numpy.
ZS/ZW use full-period dated-outright bars and definition history. Other new
symbols use parent prices and four definition snapshots, with at most two
requests in flight. Existing annual downloads
are resumed without overlap. Timing logs go to stderr; failures are not retried.
"""
from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
import csv
import datetime as dt
import gzip
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from download_databento_gold import load_key, open_request

ROOT = Path(__file__).resolve().parents[1]
DESTINATION = ROOT / "data/future/raw/databento_commodities"
START, END = "2023-01-01T00:00:00Z", "2026-04-11T00:00:00Z"
DATASETS = {
    "ZR": "GLBX.MDP3", "LBR": "GLBX.MDP3", "TT": "GLBX.MDP3",
    "KE": "GLBX.MDP3", "ZW": "GLBX.MDP3", "ZS": "GLBX.MDP3", "ZM": "GLBX.MDP3", "CSC": "GLBX.MDP3",
    "SB": "IFUS.IMPACT", "SF": "IFUS.IMPACT", "CT": "IFUS.IMPACT", "OJ": "IFUS.IMPACT",
    "W": "IFEU.IMPACT",
}
BUILDABLE = {"KE", "ZM", "SF", "ZS", "ZW"}
DATED_ONLY_MONTHS = {"ZS": "FHKNQUX", "ZW": "HKNUZ"}
MAX_CONCURRENT_REQUESTS = 2


@contextmanager
def timed(stage, detail=""):
    started = perf_counter()
    status = "failed"
    try:
        yield
        status = "ok"
    finally:
        print(f"[timing] {stage} {detail}: {perf_counter()-started:.3f}s ({status})",
              file=sys.stderr, flush=True)


def bounded_map(function, items):
    """At most two requests in flight; stop scheduling on the first failure.

    An already running transfer may finish and save its receipt. No retries,
    and no queued backlog that could start new purchases after a failure.
    """
    items = list(items)
    results = [None] * len(items)
    remaining = iter(enumerate(items))
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_REQUESTS) as pool:
        active = {}
        def submit_next():
            entry = next(remaining, None)
            if entry is not None:
                index, item = entry
                active[pool.submit(function, item)] = index
        for _ in range(MAX_CONCURRENT_REQUESTS):
            submit_next()
        while active:
            completed, _ = wait(active, return_when=FIRST_COMPLETED)
            # Inspect all completed results before scheduling any more work.
            for future in completed:
                results[active.pop(future)] = future.result()
            for _ in completed:
                submit_next()
    return results


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def base_request(symbol):
    if symbol in DATED_ONLY_MONTHS:
        names = [f"{symbol}{month}{year % 10}" for year in range(2022, 2028)
                 for month in DATED_ONLY_MONTHS[symbol]]
        return {"dataset": DATASETS[symbol], "symbols": ",".join(names), "stype_in": "raw_symbol",
                "start": START, "end": END}
    return {"dataset": DATASETS[symbol], "symbols": symbol + ".FUT", "stype_in": "parent",
            "start": START, "end": END}


def local_path(relative, symbol):
    path = ROOT / relative
    if path.is_symlink() or not path.resolve().is_relative_to((DESTINATION / symbol).resolve()):
        raise ValueError("Receipt path is outside its commodity folder or is a symlink.")
    return path


def saved_receipt(symbol):
    """Honor actual receipt filenames, including existing batch downloads."""
    path = DESTINATION / symbol / "receipt.json"
    if path.is_symlink() or (DESTINATION / symbol).is_symlink():
        raise ValueError("Refusing a symlink input directory/receipt.")
    if not path.exists():
        return {"request": base_request(symbol), "downloads": {}}
    result = json.loads(path.read_text())
    if result["request"] != base_request(symbol):
        raise ValueError("Existing receipt has different dates or dataset; preserve it separately.")
    for record in result["downloads"].values():
        source = local_path(record["path"], symbol)
        if not source.is_file() or digest(source) != record["sha256_compressed"]:
            raise ValueError("Existing source checksum mismatch; no repeat purchase attempted.")
    return result


def requests_for(symbol, schema, *, annual=False):
    """One price request; retain small yearly contract-definition snapshots.

    Databento supports full-period streaming ranges (no stream size limit):
    https://databento.com/docs/api-historical/basics/size-limits
    Annual price ranges are retained solely for legacy plans/cache resumes.
    """
    if not annual and (schema == "ohlcv-1d" or symbol in DATED_ONLY_MONTHS):
        yield {**base_request(symbol), "schema": schema}
        return
    for year in range(2023, 2027):
        start = f"{year}-01-01T00:00:00Z"
        end = f"{year}-01-02T00:00:00Z" if schema == "definition" else min(f"{year+1}-01-01T00:00:00Z", END)
        yield {**base_request(symbol), "schema": schema, "start": start, "end": end}


def task_path(symbol, request):
    name = f"{request['schema']}_{request['start'][:10]}_{request['end'][:10]}.csv.gz"
    return DESTINATION / symbol / "chunks_v2" / name


def chunk_artifacts(symbol, request):
    path = task_path(symbol, request)
    return [path, *(path.with_suffix(path.suffix + suffix)
                    for suffix in (".json", ".part", ".attempt.json"))]


def has_chunk_state(symbol, request):
    return any(path.exists() or path.is_symlink() for path in chunk_artifacts(symbol, request))


def price_requests_for(symbol):
    """Never buy a full range over cached or potentially billed annual data."""
    full = next(requests_for(symbol, "ohlcv-1d"))
    annual = list(requests_for(symbol, "ohlcv-1d", annual=True))
    has_annual = any(has_chunk_state(symbol, request) for request in annual)
    if has_annual and has_chunk_state(symbol, full):
        raise ValueError("Overlapping full-period and annual request state needs review; no purchase attempted.")
    return annual if has_annual else [full]


def existing_chunk(symbol, request):
    path = task_path(symbol, request)
    local_path(str(path.relative_to(ROOT)), symbol)
    receipt = path.with_suffix(path.suffix + ".json")
    if path.exists() or receipt.exists():
        record = json.loads(receipt.read_text()) if receipt.exists() else None
        if (not record or record["request"] != request or not path.is_file()
                or path.is_symlink() or receipt.is_symlink() or digest(path) != record["sha256_compressed"]):
            raise ValueError("Existing chunk lacks a matching receipt/checksum.")
        return record
    if path.with_suffix(path.suffix + ".part").exists() or path.with_suffix(path.suffix + ".attempt.json").exists():
        raise ValueError("An interrupted request needs review before a potentially billable retry.")
    return None


def metadata(key, endpoint, request):
    if endpoint not in {"metadata.get_cost", "metadata.get_record_count"}:
        raise ValueError("Quote mode permits only cost and count metadata.")
    with open_request(key, endpoint, request) as response:
        value = json.load(response)
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value < 0:
        raise ValueError("Invalid metadata result.")
    if endpoint == "metadata.get_record_count" and value != int(value):
        raise ValueError("Metadata record count must be an integer.")
    return value


def quote_task(key, symbol, request):
    saved = existing_chunk(symbol, request)
    if request["schema"] == "definition" and symbol not in DATED_ONLY_MONTHS:
        widened = {**request, "end": request["start"][:4] + "-01-08T00:00:00Z"}
        wide_saved = existing_chunk(symbol, widened)
        if saved and wide_saved:
            raise ValueError("Overlapping definition snapshots need review.")
        if wide_saved:
            request, saved = widened, wide_saved
    if saved:
        return {"symbol": symbol, "request": request, "cost_usd": 0,
                "record_count": saved["record_count"], "cached": True}
    count = int(metadata(key, "metadata.get_record_count", request))
    # Holiday/weekend snapshots can be empty. Widen only that small request.
    if not count and request["schema"] == "definition" and symbol not in DATED_ONLY_MONTHS:
        request = {**request, "end": request["start"][:4] + "-01-08T00:00:00Z"}
        saved = existing_chunk(symbol, request)
        if saved:
            return {"symbol": symbol, "request": request, "cost_usd": 0,
                    "record_count": saved["record_count"], "cached": True}
        count = int(metadata(key, "metadata.get_record_count", request))
    return {"symbol": symbol, "request": request, "cost_usd": metadata(key, "metadata.get_cost", request),
            "record_count": count, "cached": False}


def make_plan(symbols):
    with timed("quoting", ",".join(symbols)):
        return _make_plan(symbols)


def _make_plan(symbols):
    jobs, reused = [], []
    with timed("validation", "existing sources and request state"):
        for symbol in symbols:
            receipt = saved_receipt(symbol)
            for schema in ("definition", "ohlcv-1d"):
                if schema in receipt["downloads"]:
                    reused.append({"symbol": symbol, "schema": schema, "path": receipt["downloads"][schema]["path"]})
                else:
                    requests = price_requests_for(symbol) if schema == "ohlcv-1d" else requests_for(symbol, schema)
                    jobs.extend((symbol, request) for request in requests)
        # Fail on partial/unreceipted state before loading credentials or quoting.
        for symbol, request in jobs:
            existing_chunk(symbol, request)
            if request["schema"] == "definition" and symbol not in DATED_ONLY_MONTHS:
                existing_chunk(symbol, {**request, "end": request["start"][:4]+"-01-08T00:00:00Z"})
    if jobs:
        key = load_key()
        tasks = bounded_map(lambda job: quote_task(key, *job), jobs)
    else:
        tasks = []
    return {"version": 3, "quoted_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "symbols": symbols, "tasks": tasks, "reused_sources": reused,
            "incremental_estimate_usd": sum(t["cost_usd"] for t in tasks),
            "empty_requests": [t["request"] for t in tasks if not t["record_count"]],
            "market_data_downloaded_by_this_quote": False,
            "max_concurrent_requests": MAX_CONCURRENT_REQUESTS,
            "method": "ZS/ZW: full-period standard dated-outright bars and definitions (2022-2027 maturities). Other products: parent prices and yearly definition snapshots.",
            "limitations": ["Counts do not guarantee usable outright/front-contract coverage.",
                            "Snapshot coverage and metadata timing must pass offline validation.",
                            "Intermediate contract-definition revisions are not audited by snapshots.",
                            "Estimate is usage pricing; actual account credit/cash charges are unverified."]}


def fetch_chunk(key, task):
    from compression import zstd
    symbol, request = task["symbol"], task["request"]
    saved = existing_chunk(symbol, request)
    if saved:
        return saved
    path = task_path(symbol, request)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(path.suffix + ".part")
    attempt = path.with_suffix(path.suffix + ".attempt.json")
    # Reserve potential billing BEFORE sending; never silently repeat failures.
    with attempt.open("x") as out:
        json.dump({"request": request, "reserved_cost_usd": task["cost_usd"]}, out)
    params = {**request, "encoding": "csv", "compression": "zstd", "stype_out": "instrument_id",
              "pretty_px": "true", "pretty_ts": "true"}
    label = f"{symbol} {request['schema']} {request['start'][:10]}..{request['end'][:10]}"
    print(f"Downloading {label}", flush=True)
    with timed("downloading", label):
        with partial.open("xb") as destination, open_request(key, "timeseries.get_range", params) as response:
            with zstd.ZstdFile(response, "rb") as source, gzip.GzipFile(fileobj=destination, mode="wb", compresslevel=1) as out:
                while block := source.read(1024 * 1024):
                    out.write(block)
    with timed("validation", label):
        with gzip.open(partial, "rt", newline="") as source:
            count = sum(1 for _ in csv.DictReader(source))
        if count != task["record_count"]:
            raise ValueError("Record count differs from quote; partial retained for review.")
        checksum = digest(partial)
    partial.rename(path)
    record = {"request": request, "path": str(path.relative_to(ROOT)), "record_count": count,
              "quoted_cost_usd": task["cost_usd"], "sha256_compressed": checksum}
    with path.with_suffix(path.suffix + ".json").open("x") as out:
        json.dump(record, out, indent=2)
    return record


def assemble(symbol, schema, records, receipt):
    with timed("assembly", f"{symbol} {schema}"):
        return _assemble(symbol, schema, records, receipt)


def _assemble(symbol, schema, records, receipt):
    with timed("validation", f"{symbol} {schema} assembly inputs"):
        for record in records:
            if digest(local_path(record["path"], symbol)) != record["sha256_compressed"]:
                raise ValueError("Source checksum changed before assembly.")
    # Point at the verified full-period gzip: no second decode/re-encode/copy.
    if len(records) == 1 and (schema == "ohlcv-1d" or symbol in DATED_ONLY_MONTHS):
        record = records[0]
        if record["request"] != {**base_request(symbol), "schema": schema}:
            raise ValueError("A single price chunk must cover the full requested period.")
        save_source_receipt(symbol, schema, dict(record), receipt)
        return
    name = "definition_snapshots_2023_2026.csv.gz" if schema == "definition" else "ohlcv-1d_yearly_2023_2026.csv.gz"
    path = DESTINATION / symbol / name
    if path.exists():
        raise ValueError("An unreceipted combined file exists; refusing to overwrite it.")
    partial = path.with_suffix(path.suffix + ".part")
    fields, count = None, 0
    with gzip.open(partial, "xt", newline="", compresslevel=1) as out:
        writer = None
        for record in records:
            with gzip.open(local_path(record["path"], symbol), "rt", newline="") as source:
                reader = csv.DictReader(source)
                if fields is None:
                    fields = reader.fieldnames
                    writer = csv.DictWriter(out, fieldnames=fields)
                    writer.writeheader()
                elif fields != reader.fieldnames:
                    raise ValueError("Source headers differ between chunks.")
                for row in reader:
                    writer.writerow(row)
                    count += 1
    if count != sum(r["record_count"] for r in records):
        raise ValueError("Combined count differs from verified chunks; partial retained.")
    partial.rename(path)
    record = {"path": str(path.relative_to(ROOT)), "sha256_compressed": digest(path), "record_count": count,
              "quoted_cost_usd": sum(r["quoted_cost_usd"] for r in records),
              "source_snapshots" if schema == "definition" else "source_chunks": records}
    save_source_receipt(symbol, schema, record, receipt)


def save_source_receipt(symbol, schema, record, receipt):
    if schema in receipt["downloads"]:
        raise ValueError("Completed sources must be reused, never replaced.")
    receipt["downloads"][schema] = record
    receipt_path = DESTINATION / symbol / "receipt.json"
    temporary = receipt_path.with_suffix(".json.tmp")
    with temporary.open("x") as out:
        json.dump(receipt, out, indent=2)
    temporary.replace(receipt_path)


def download(plan, cap):
    with timed("download_total"):
        return _download(plan, cap)


def _download(plan, cap):
    if plan.get("version") not in {2, 3} or plan["empty_requests"]:
        raise ValueError("Plan has an unsupported version or missing data. No purchase made.")
    if (not math.isfinite(cap) or cap <= 0 or not math.isfinite(plan["incremental_estimate_usd"])
            or plan["incremental_estimate_usd"] < 0 or plan["incremental_estimate_usd"] > cap):
        raise ValueError("Plan estimate exceeds the approved cap; no purchase made.")
    validate_plan(plan)
    from compression import zstd  # Check support before any paid request.
    del zstd
    with timed("validation", "existing receipts/checksums"):
        receipts = {symbol: saved_receipt(symbol) for symbol in plan["symbols"]}
    # The approved ZS/ZW cap covers already completed sources as well as any
    # pending transfers, so a resumed invocation cannot reset the budget.
    total = sum(record["quoted_cost_usd"] for symbol, receipt in receipts.items()
                if symbol in DATED_ONLY_MONTHS for record in receipt["downloads"].values())
    pending, groups = [], {}
    for task in plan["tasks"]:
        symbol, request = task["symbol"], task["request"]
        schema = request["schema"]
        if schema in receipts[symbol]["downloads"]:
            continue
        if schema == "ohlcv-1d":
            # A plan may have been quoted before a different process ran.
            full = next(requests_for(symbol, schema))
            if request == full:
                conflicts = requests_for(symbol, schema, annual=True)
            else:
                conflicts = [full]
            if any(has_chunk_state(symbol, other) for other in conflicts):
                raise ValueError("Overlapping price download state appeared after quoting; review before purchasing.")
        elif symbol not in DATED_ONLY_MONTHS:
            # A short and widened snapshot overlap; don't buy either twice.
            other_end = "-01-08T00:00:00Z" if request["end"][5:10] == "01-02" else "-01-02T00:00:00Z"
            other = {**request, "end": request["start"][:4]+other_end}
            if has_chunk_state(symbol, other):
                raise ValueError("Overlapping definition request state appeared after quoting; review before purchasing.")
        saved = existing_chunk(symbol, request)
        groups.setdefault((symbol, schema), []).append((task, saved))
        total += saved["quoted_cost_usd"] if saved else task["cost_usd"]
        if not saved:
            pending.append(task)
    if not math.isfinite(total) or total > cap:
        raise ValueError("Saved and pending chunk estimates exceed the cap; no purchase made.")
    for symbol, receipt in receipts.items():
        if any(schema not in receipt["downloads"] and (symbol, schema) not in groups
               for schema in ("definition", "ohlcv-1d")):
            raise ValueError("Plan omits a required schema without a verified completed source.")
    key = load_key() if pending else None
    with timed("quoting", "pre-download cost recheck"):
        costs = bounded_map(lambda task: metadata(key, "metadata.get_cost", task["request"]), pending)
        for task, current in zip(pending, costs):
            if current > task["cost_usd"] + 1e-9:
                raise ValueError("Price increased. Obtain a fresh quote before downloading.")
    if pending and any(task["symbol"] in DATED_ONLY_MONTHS for task in pending):
        audit = {"checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(), "cap_usd": cap,
                 "cumulative_reserved_quote_usd": total, "actual_cash_charge_verified": False,
                 "pending": [{"request": task["request"], "cost_usd": cost}
                             for task, cost in zip(pending, costs)]}
        DESTINATION.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        with (DESTINATION/f"pre_download_cost_recheck_{stamp}.json").open("x") as out:
            json.dump(audit, out, indent=2)
    # Preflight every output before starting any potentially billable transfer.
    for symbol, schema in groups:
        name = "definition_snapshots_2023_2026.csv.gz" if schema == "definition" else "ohlcv-1d_yearly_2023_2026.csv.gz"
        combined = DESTINATION / symbol / name
        if any(p.exists() or p.is_symlink() for p in (combined, combined.with_suffix(combined.suffix+".part"),
                                                       DESTINATION/symbol/"receipt.json.tmp")):
            raise ValueError("Unreceipted assembly output needs review before any purchase.")
    completed = bounded_map(lambda task: fetch_chunk(key, task), pending)
    fetched = {str(task_path(t["symbol"], t["request"])): record for t, record in zip(pending, completed)}
    for (symbol, schema), items in groups.items():
        records = [saved or fetched[str(task_path(symbol, task["request"]))] for task, saved in items]
        assemble(symbol, schema, records, receipts[symbol])
    print("Raw data saved. Existing completed sources were reused.", flush=True)


def validate_plan(plan):
    """Reject duplicates, overlaps or changed request scope before spending."""
    symbols = plan["symbols"]
    if not symbols or len(set(symbols)) != len(symbols) or not set(symbols) <= DATASETS.keys():
        raise ValueError("Invalid or duplicate plan symbols.")
    groups = {}
    for task in plan["tasks"]:
        symbol, request = task["symbol"], task["request"]
        if symbol not in symbols or request.get("schema") not in {"definition", "ohlcv-1d"}:
            raise ValueError("Invalid plan task scope.")
        schema = request["schema"]
        expected = {**base_request(symbol), "schema": schema, "start": request["start"], "end": request["end"]}
        if request != expected:
            raise ValueError("Request differs from the supported symbol/dataset parameters.")
        if (not math.isfinite(task["cost_usd"]) or task["cost_usd"] < 0
                or type(task["record_count"]) is not int or task["record_count"] <= 0):
            raise ValueError("Invalid cost or record count in plan.")
        groups.setdefault((symbol, schema), []).append(request)
    if not math.isclose(sum(t["cost_usd"] for t in plan["tasks"]), plan["incremental_estimate_usd"], abs_tol=1e-9):
        raise ValueError("Plan total differs from task estimates.")
    for (symbol, schema), requests in groups.items():
        if symbol in DATED_ONLY_MONTHS:
            if requests != [{**base_request(symbol), "schema": schema}]:
                raise ValueError("Dated-outright requests must cover the approved full period exactly once.")
        elif schema == "ohlcv-1d":
            if requests not in [list(requests_for(symbol, schema)), list(requests_for(symbol, schema, annual=True))]:
                raise ValueError("Price requests must cover the full period exactly once, in chronological order.")
        else:
            expected = list(requests_for(symbol, schema))
            if len(requests) != len(expected):
                raise ValueError("Expected four contract-definition snapshots.")
            for request, original in zip(requests, expected):
                widened = {**original, "end": original["start"][:4]+"-01-08T00:00:00Z"}
                if request not in (original, widened):
                    raise ValueError("Unexpected definition snapshot range.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--symbols", nargs="+", choices=sorted(DATASETS), default=["KE", "ZM"])
    scope.add_argument("--all", action="store_true", help="Quote all roots, including unresolved TT")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--plan", type=Path, help="Exact saved quote to download/resume")
    parser.add_argument("--max-cost-usd", type=float)
    parser.add_argument("--build", action="store_true", help="After download, build missing corrected outputs")
    parser.add_argument("--self-test", action="store_true", help="Offline cache/budget/transfer regression checks")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if not args.download:
        if args.plan or args.build:
            parser.error("--plan and --build require --download.")
        symbols = sorted(DATASETS) if args.all else sorted(set(args.symbols))
        plan = make_plan(symbols)
        DESTINATION.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        path = DESTINATION / ("quote_missing_" + "_".join(symbols) + "_" + stamp + ".json")
        with path.open("x") as out:
            json.dump(plan, out, indent=2)
        print(json.dumps({"plan": str(path.relative_to(ROOT)), "symbols": symbols,
                          "incremental_estimate_usd": plan["incremental_estimate_usd"],
                          "reused_sources": plan["reused_sources"], "empty_requests": plan["empty_requests"],
                          "paid_requests_made": False}, indent=2))
        return
    if not args.plan or args.max_cost_usd is None or not math.isfinite(args.max_cost_usd) or args.max_cost_usd <= 0:
        parser.error("--download requires a saved --plan and positive --max-cost-usd.")
    plan = json.loads(args.plan.read_text())
    if args.build and not set(plan["symbols"]) <= BUILDABLE:
        parser.error("Selected symbols do not have offline product checks.")
    download(plan, args.max_cost_usd)
    if args.build:
        with timed("offline_build", ",".join(plan["symbols"])):
            subprocess.run([sys.executable, "-B", str(ROOT / "scripts/build_databento_commodity_csv.py"),
                            "--reuse-existing", "--symbols", *plan["symbols"]], check=True)


def self_test():
    import copy
    import io
    import tempfile
    import threading
    import unittest
    from unittest.mock import patch
    from compression import zstd

    class DownloadTests(unittest.TestCase):
        def setUp(self):
            self.temp = tempfile.TemporaryDirectory()
            self.root = Path(self.temp.name)
            self.raw = self.root/"data/future/raw/databento_commodities"
            self.patches = [patch(__name__+".ROOT", self.root), patch(__name__+".DESTINATION", self.raw),
                            patch(__name__+".load_key", return_value="test-only"), patch(__name__+".open_request")]
            self.mocks = [p.start() for p in self.patches]
            self.addCleanup(self.temp.cleanup)
            for p in self.patches:
                self.addCleanup(p.stop)

        def response(self, key, endpoint, request):
            if endpoint == "metadata.get_cost":
                return io.BytesIO(b"0.01")
            if endpoint == "metadata.get_record_count":
                return io.BytesIO(b"1")
            self.assertEqual(endpoint, "timeseries.get_range")
            self.assertEqual(request["compression"], "zstd")
            return io.BytesIO(zstd.compress(b"ts_event,instrument_id,close\n2023-01-03,123,30.25\n"))

        def plan(self):
            self.mocks[-1].side_effect = self.response
            return make_plan(["SF"])

        def legacy_plan(self):
            tasks = [{"symbol":"SF", "request":r, "cost_usd":0.01, "record_count":1, "cached":False}
                     for schema in ("definition", "ohlcv-1d")
                     for r in requests_for("SF", schema, annual=True)]
            return {"version":2, "symbols":["SF"], "tasks":tasks, "empty_requests":[],
                    "incremental_estimate_usd":0.08}

        def paid_calls(self):
            return [call for call in self.mocks[-1].call_args_list if call.args[1] == "timeseries.get_range"]

        def cache(self, request, cost=0.01):
            task = {"symbol":"SF", "request":request, "cost_usd":cost, "record_count":1}
            self.mocks[-1].side_effect = self.response
            return fetch_chunk("test-only", task)

        def test_existing_batch_files_are_reused_without_network(self):
            folder=self.raw/"KE"; folder.mkdir(parents=True)
            receipt={"request":base_request("KE"),"downloads":{}}
            for schema in ("definition","ohlcv-1d"):
                path=folder/(schema+"_batch.csv.gz"); path.write_bytes(b"unchanged raw bytes")
                receipt["downloads"][schema]={"path":str(path.relative_to(self.root)),"sha256_compressed":digest(path)}
            (folder/"receipt.json").write_text(json.dumps(receipt))
            plan=make_plan(["KE"])
            self.assertEqual(plan["tasks"],[])
            self.assertEqual(plan["incremental_estimate_usd"],0)
            self.mocks[-1].assert_not_called()
            path.write_bytes(b"changed")
            with self.assertRaises(ValueError): make_plan(["KE"])

        def test_annual_price_chunks_have_no_gaps_or_overlaps(self):
            requests=list(requests_for("SF","ohlcv-1d",annual=True))
            self.assertEqual(len(requests),4)
            self.assertEqual(requests[0]["start"],START)
            self.assertEqual(requests[-1]["end"],END)
            for before,after in zip(requests,requests[1:]):
                self.assertEqual(before["end"],after["start"])

        def test_new_price_request_covers_full_period_and_snapshots_stay_small(self):
            self.assertEqual(list(requests_for("SF","ohlcv-1d")),
                             [{**base_request("SF"),"schema":"ohlcv-1d"}])
            definitions = list(requests_for("SF","definition"))
            self.assertEqual(len(definitions),4)
            for r in definitions:
                self.assertEqual(dt.datetime.fromisoformat(r["end"])-dt.datetime.fromisoformat(r["start"]),
                                 dt.timedelta(days=1))

        def test_failed_stream_cannot_be_silently_rebilled(self):
            request=next(requests_for("SF","definition"))
            path=task_path("SF",request); path.parent.mkdir(parents=True)
            path.with_suffix(path.suffix+".attempt.json").write_text("{}")
            with self.assertRaises(ValueError): existing_chunk("SF",request)
            self.mocks[-1].assert_not_called()

        def test_dated_grains_quote_only_required_full_history(self):
            self.mocks[-1].side_effect = self.response
            plan = make_plan(["ZS", "ZW"])
            self.assertEqual(len(plan["tasks"]), 4)
            self.assertAlmostEqual(plan["incremental_estimate_usd"], 0.04)
            self.assertEqual(len(self.paid_calls()), 0)
            validate_plan(plan)
            for task in plan["tasks"]:
                self.assertEqual(task["request"]["stype_in"], "raw_symbol")
                self.assertEqual(task["request"]["start"], START)
                self.assertEqual(task["request"]["end"], END)
            tampered = copy.deepcopy(plan)
            tampered["tasks"][0]["request"]["symbols"] += ",GCZ5"
            with self.assertRaises(ValueError): validate_plan(tampered)

        def test_dated_grains_budget_recheck_and_completed_source_reuse(self):
            self.mocks[-1].side_effect = self.response
            plan = make_plan(["ZS", "ZW"])
            with self.assertRaises(ValueError): download(plan, 0.03)
            self.assertEqual(len(self.paid_calls()), 0)
            download(plan, 0.25)
            self.assertEqual(len(self.paid_calls()), 4)
            for symbol in ("ZS", "ZW"):
                receipt = saved_receipt(symbol)
                self.assertEqual(set(receipt["downloads"]), {"definition", "ohlcv-1d"})
                self.assertNotIn("source_snapshots", receipt["downloads"]["definition"])
            self.mocks[-1].reset_mock()
            download(plan, 0.25)
            self.mocks[-1].assert_not_called()
            # A smaller cap cannot disregard earlier transfers on resume.
            with self.assertRaises(ValueError): download(plan, 0.03)

        def test_dated_grain_price_increase_stops_before_paid_calls(self):
            self.mocks[-1].side_effect = self.response
            plan = make_plan(["ZS", "ZW"])
            self.mocks[-1].side_effect = lambda key, endpoint, request: io.BytesIO(b"0.2")
            with self.assertRaises(ValueError): download(plan, 0.25)
            self.assertEqual(len(self.paid_calls()), 0)

        def test_over_budget_rejected_before_network(self):
            plan={"version":2,"empty_requests":[],"incremental_estimate_usd":2}
            with self.assertRaises(ValueError): download(plan,1)
            self.mocks[-1].assert_not_called()

        def test_quote_mode_uses_only_metadata(self):
            def response(key,endpoint,request):
                self.assertIn(endpoint,{"metadata.get_cost","metadata.get_record_count"})
                return io.BytesIO(b"0.01" if endpoint.endswith("get_cost") else b"3")
            self.mocks[-1].side_effect=response
            plan=make_plan(["SF"])
            self.assertEqual(len(plan["tasks"]),5)
            self.assertEqual(self.mocks[-1].call_count,10)
            self.assertAlmostEqual(plan["incremental_estimate_usd"],0.05)

        def test_compressed_chunk_is_saved_and_resume_does_not_request_again(self):
            request=next(requests_for("SF","ohlcv-1d"))
            task={"symbol":"SF","request":request,"cost_usd":0.01,"record_count":1}
            csv_bytes=b"ts_event,instrument_id,close\n2023-01-03,123,30.25\n"
            self.mocks[-1].return_value=io.BytesIO(zstd.compress(csv_bytes))
            record=fetch_chunk("test-only",task)
            with gzip.open(self.root/record["path"],"rb") as src:
                self.assertEqual(src.read(),csv_bytes)
            again=fetch_chunk("test-only",task)
            self.assertEqual(record,again)
            self.assertEqual(self.mocks[-1].call_count,1)
            receipt={"request":base_request("SF"),"downloads":{}}
            # Adoption must neither decompress nor recompress the single file.
            with patch(__name__+".gzip.open",side_effect=AssertionError("Unexpected recompression")):
                assemble("SF","ohlcv-1d",[record],receipt)
            self.assertEqual(saved_receipt("SF")["downloads"]["ohlcv-1d"]["record_count"],1)
            self.assertEqual(receipt["downloads"]["ohlcv-1d"]["path"],record["path"])

        def test_two_parallel_downloads_complete_and_resume_without_network(self):
            plan = self.plan()
            active = maximum = 0
            lock, barrier = threading.Lock(), threading.Barrier(2)
            original = fetch_chunk
            first_two = {id(t) for t in plan["tasks"][:2]}
            def tracked(key, task):
                nonlocal active, maximum
                with lock:
                    active += 1
                    maximum = max(maximum, active)
                try:
                    if id(task) in first_two:
                        barrier.wait(timeout=5)
                    return original(key, task)
                finally:
                    with lock: active -= 1
            with patch(__name__+".fetch_chunk", side_effect=tracked):
                download(plan, 0.10)
            self.assertEqual(maximum,2)
            self.assertEqual(len(self.paid_calls()),5)
            receipt = saved_receipt("SF")
            self.assertEqual(receipt["downloads"]["definition"]["record_count"],4)
            self.assertEqual(receipt["downloads"]["ohlcv-1d"]["record_count"],1)
            hashes = {p:digest(p) for p in self.raw.rglob('*') if p.is_file()}
            self.mocks[-1].reset_mock()
            download(plan, 0.10)
            self.assertEqual(make_plan(["SF"])["tasks"],[])
            self.mocks[-1].assert_not_called()
            self.assertEqual(hashes,{p:digest(p) for p in hashes})

        def test_bounded_scheduler_stops_after_failure_without_retries(self):
            barrier = threading.Barrier(2)
            calls = []
            def fail(item):
                calls.append(item)
                barrier.wait(timeout=5)
                raise RuntimeError("Transfer interrupted")
            with self.assertRaises(RuntimeError):
                bounded_map(fail, range(10))
            self.assertCountEqual(calls,[0,1])

        def test_quote_requests_are_bounded_to_two(self):
            lock, barrier = threading.Lock(), threading.Barrier(2)
            active = maximum = started = 0
            original = quote_task
            def tracked(*args):
                nonlocal active, maximum, started
                with lock:
                    active += 1; started += 1
                    ordinal = started
                    maximum = max(maximum, active)
                try:
                    if ordinal <= 2: barrier.wait(timeout=5)
                    return original(*args)
                finally:
                    with lock: active -= 1
            with patch(__name__+".quote_task", side_effect=tracked): self.plan()
            self.assertEqual(maximum,2)
            self.assertFalse(self.paid_calls())

        def test_price_increase_aborts_entire_plan_before_paid_calls(self):
            plan = self.plan()
            def increased(key, endpoint, request):
                if endpoint == "metadata.get_cost": return io.BytesIO(b"0.02")
                return self.response(key,endpoint,request)
            self.mocks[-1].side_effect = increased
            with self.assertRaisesRegex(ValueError,"Price increased"): download(plan,1)
            self.assertFalse(self.paid_calls())

        def test_duplicate_or_overlapping_plan_rejected_before_network(self):
            plan = self.plan()
            bad = copy.deepcopy(plan)
            bad["tasks"].append(copy.deepcopy(bad["tasks"][-1]))
            bad["incremental_estimate_usd"] += 0.01
            self.mocks[-1].reset_mock()
            with self.assertRaises(ValueError): download(bad,1)
            bad = copy.deepcopy(plan)
            bad["tasks"].extend(self.legacy_plan()["tasks"][-4:])
            bad["incremental_estimate_usd"] += 0.04
            with self.assertRaises(ValueError): download(bad,1)
            self.mocks[-1].assert_not_called()

        def test_legacy_plan_and_partial_annual_cache_resume_without_overlap(self):
            annual = list(requests_for("SF","ohlcv-1d",annual=True))
            record = self.cache(annual[0])
            original_hash = record["sha256_compressed"]
            self.mocks[-1].reset_mock()
            plan = make_plan(["SF"])
            prices = [t for t in plan["tasks"] if t["request"]["schema"]=="ohlcv-1d"]
            self.assertEqual([t["request"] for t in prices],annual)
            self.assertTrue(prices[0]["cached"])
            self.assertEqual(prices[0]["cost_usd"],0)
            # The old version-2 approved shape also resumes the cached year.
            download(self.legacy_plan(),0.10)
            self.assertEqual(len(self.paid_calls()),7)
            paid_ranges = [(c.args[2]["schema"],c.args[2]["start"],c.args[2]["end"]) for c in self.paid_calls()]
            self.assertNotIn(("ohlcv-1d",annual[0]["start"],annual[0]["end"]),paid_ranges)
            self.assertEqual(digest(self.root/record["path"]),original_hash)
            self.assertEqual(saved_receipt("SF")["downloads"]["ohlcv-1d"]["record_count"],4)

        def test_annual_attempt_blocks_full_period_purchase_and_fresh_quote(self):
            plan = self.plan()
            request = next(requests_for("SF","ohlcv-1d",annual=True))
            path = task_path("SF",request); path.parent.mkdir(parents=True)
            path.with_suffix(path.suffix+".attempt.json").write_text('{}')
            self.mocks[-1].reset_mock()
            with self.assertRaises(ValueError): download(plan,1)
            with self.assertRaises(ValueError): make_plan(["SF"])
            self.mocks[-1].assert_not_called()

        def test_full_period_attempt_blocks_old_annual_plan(self):
            request = next(requests_for("SF","ohlcv-1d"))
            path = task_path("SF",request); path.parent.mkdir(parents=True)
            path.with_suffix(path.suffix+".attempt.json").write_text('{}')
            with self.assertRaises(ValueError): download(self.legacy_plan(),1)
            self.mocks[-1].assert_not_called()

        def test_record_mismatch_retained_and_cannot_be_rebilled(self):
            request=next(requests_for("SF","ohlcv-1d"))
            task={"symbol":"SF","request":request,"cost_usd":0.01,"record_count":2}
            self.mocks[-1].side_effect=self.response
            with self.assertRaisesRegex(ValueError,"Record count"): fetch_chunk("test-only",task)
            with self.assertRaises(ValueError): fetch_chunk("test-only",task)
            self.assertEqual(len(self.paid_calls()),1)
            self.assertTrue(task_path("SF",request).with_suffix('.gz.part').exists())

        def test_connection_failure_reserves_attempt_before_request(self):
            request=next(requests_for("SF","ohlcv-1d"))
            task={"symbol":"SF","request":request,"cost_usd":0.01,"record_count":1}
            self.mocks[-1].side_effect=RuntimeError("Network failed")
            with self.assertRaises(RuntimeError): fetch_chunk("test-only",task)
            with self.assertRaises(ValueError): fetch_chunk("test-only",task)
            self.assertEqual(len(self.paid_calls()),1)

        def test_definition_widening_is_small_and_cached_widened_range_reused(self):
            narrow=next(requests_for("SF","definition"))
            wide={**narrow,"end":"2023-01-08T00:00:00Z"}
            def empty_holiday(key,endpoint,request):
                if endpoint=="metadata.get_record_count" and request==narrow: return io.BytesIO(b"0")
                return self.response(key,endpoint,request)
            self.mocks[-1].side_effect=empty_holiday
            task=quote_task("test-only","SF",narrow)
            self.assertEqual(task["request"],wide)
            self.assertFalse(self.paid_calls())
            self.cache(wide)
            self.mocks[-1].reset_mock()
            self.assertTrue(quote_task("test-only","SF",narrow)["cached"])
            self.mocks[-1].assert_not_called()

        def test_existing_assembly_file_prevents_purchase_and_is_not_overwritten(self):
            plan=self.plan()
            path=self.raw/"SF/ohlcv-1d_yearly_2023_2026.csv.gz"
            path.parent.mkdir(parents=True); path.write_bytes(b"preserve")
            with self.assertRaises(ValueError): download(plan,1)
            self.assertFalse(self.paid_calls())
            self.assertEqual(path.read_bytes(),b"preserve")

        def test_timing_logs_include_failed_stages(self):
            output=io.StringIO()
            with patch(__name__+".sys.stderr",output):
                with self.assertRaises(RuntimeError):
                    with timed("validation","test"):
                        raise RuntimeError("invalid")
            self.assertIn("[timing] validation test:",output.getvalue())
            self.assertIn("(failed)",output.getvalue())

    suite=unittest.defaultTestLoader.loadTestsFromTestCase(DownloadTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
