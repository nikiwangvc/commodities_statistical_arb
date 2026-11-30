"""Quote a dated top-up scope or execute the reviewed quote with the legacy downloader."""
import argparse
import csv
from datetime import date, datetime, timezone
import getpass
import gzip
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import runpy
from urllib.error import HTTPError

if __package__:
    from .databento_key_store import read_key
else:
    from databento_key_store import read_key

BASE = Path("C:/CU/IEOR 4511/pdf14_collection_work")
ROOTS = ("CB", "CSC", "ZO")
DEFAULT_ROOTS = ROOTS[:2]
DATED = Path("data/dated_contracts/eligible_dated_contract_bars.csv.gz")
LATEST = DATED.with_name("eligible_dated_contract_bars_through_latest.csv.gz")
POINTER = Path("inventory/databento_topup_latest.json")
SCHEMAS = ("definition", "ohlcv-1d")
CAP = 2.0


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def current_bars(base):
    if (base / POINTER).exists():
        return base / read(base / POINTER)["dated_bars"]
    return base / (LATEST if (base / LATEST).exists() else DATED)


def last_date(path):
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as source:
        return date.fromisoformat(max(row["bar_interval_start_utc"][:10]
                                      for row in csv.DictReader(source)))


def scope_args(parser):
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument("--include-zo", action="store_true")


def scope(args, base=BASE):
    start = args.start or last_date(current_bars(base))
    end = args.end or datetime.now(timezone.utc).date()
    if start >= end:
        raise ValueError("Start must precede the exclusive end date")
    return start.isoformat(), end.isoformat(), ROOTS if args.include_zo else DEFAULT_ROOTS


def scope_tag(start, end, roots):
    return f"{start.replace('-', '')}_{end.replace('-', '')}_{'_'.join(roots)}"


def paths(base, start, end, roots):
    tag = scope_tag(start, end, roots)
    return tuple(base / "inventory" / f"databento_topup_{tag}_{kind}.json"
                 for kind in ("plan", "quote", "execution"))


def request_plan(start, end, roots):
    return {"tasks": [
        dict(root=root, target_series=[root], priority=index, hold_purchase=False,
             hold_reason=None, request=dict(dataset="GLBX.MDP3", stype_in="raw_symbol",
                                           schema=schema, start=start + "T00:00:00Z",
                                           end=end + "T00:00:00Z"))
        for index, root in enumerate(roots, 1) for schema in SCHEMAS
    ]}


def write_new(path, value):
    with path.open("x", encoding="utf-8") as out:
        json.dump(value, out, indent=2)


def validate(tasks, start, end, roots=ROOTS):
    if len(tasks) != len(roots) * len(SCHEMAS) or {(t["root"], t["request"]["schema"]) for t in tasks} != {
        (root, schema) for root in roots for schema in SCHEMAS
    }:
        raise ValueError("Expected both schemas for each selected product")
    for task in tasks:
        root, req = task["root"], task["request"]
        pattern = re.escape(root) + r"[FGHJKMNQUVXZ]\d{1,2}"
        if (req["dataset"], req["stype_in"], req["start"], req["end"]) != (
            "GLBX.MDP3", "raw_symbol", start + "T00:00:00Z", end + "T00:00:00Z"
        ) or not all(re.fullmatch(pattern, s) for s in req["symbols"].split(",")):
            raise ValueError(f"Unexpected request scope for {root}")


def build_quote(tasks, key, api, start, end):
    resolved = {}
    for root in dict.fromkeys(task["root"] for task in tasks):
        response = api.request_json(key, "symbology.resolve", {
            "dataset": "GLBX.MDP3", "symbols": root + ".FUT", "stype_in": "parent",
            "stype_out": "instrument_id", "start_date": start, "end_date": end,
        })
        mapping = response.get("mappings", response.get("result"))
        if not isinstance(mapping, dict):
            raise ValueError(f"Invalid symbology response for {root}")
        pattern = re.escape(root) + r"[FGHJKMNQUVXZ]\d{1,2}"
        symbols = sorted(s for s in mapping if re.fullmatch(pattern, s))
        if not 0 < len(symbols) <= 2000:
            raise ValueError(f"Unexpected dated contract count for {root}")
        resolved[root] = ",".join(symbols)
    quoted = [
        api.quote_one(key, task, dict(task["request"], symbols=resolved[task["root"]]))
        for task in tasks
    ]
    return {"tasks": quoted, "quoted_total_usd": sum(t.get("cost_usd", 0) for t in quoted)}


def stored_download():
    """Run the existing downloader with a credential passed only in memory."""
    sys.path.insert(0, str(BASE))
    sys.argv = [str(BASE / "download_databento_plan.py"), *sys.argv[2:]]
    original = getpass.getpass
    try:
        key = read_key()
        getpass.getpass = lambda _prompt: key
        runpy.run_path(sys.argv[0], run_name="__main__")
    except Exception as error:
        if re.search(r"returned HTTP 422\b", str(error)):
            print("Top-up metadata became unavailable (422) before download.", file=sys.stderr)
            raise SystemExit(22) from None
        raise SystemExit("Stored-key download failed. Check the acquisition manifest before retrying.") from None
    except SystemExit:
        raise SystemExit("Stored-key download failed. Check the acquisition manifest before retrying.") from None
    finally:
        getpass.getpass = original


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--quote", action="store_true")
    mode.add_argument("--execute", action="store_true")
    parser.add_argument("--budget", type=float, default=CAP)
    parser.add_argument("--key-from-store", action="store_true")
    scope_args(parser)
    args = parser.parse_args()
    try:
        start, end, roots = scope(args)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if not 0 < args.budget <= CAP:
        parser.error("--budget must be greater than zero and at most 2")
    plan_path, quote_path, execution_path = paths(BASE, start, end, roots)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BASE))
    import quote_databento_missing as api
    from download_databento_plan import sha

    if args.quote:
        plan = request_plan(start, end, roots)
        if quote_path.exists():
            if args.key_from_store:
                print(f"Reuse quote {quote_path}")
                return
            raise SystemExit(f"Reviewed quote already exists at {quote_path}")
        try:
            write_new(plan_path, plan)
        except FileExistsError:
            if read(plan_path) != plan:
                raise SystemExit(f"Existing plan differs at {plan_path}") from None
        key = read_key() if args.key_from_store else getpass.getpass("Databento API key (hidden; memory only): ").strip()
        if not key.startswith("db-") or any(c.isspace() for c in key):
            raise SystemExit("Invalid API key format")
        try:
            quote = build_quote(plan["tasks"], key, api, start, end)
        except Exception as error:
            if not args.key_from_store:
                raise
            if (isinstance(error, HTTPError) and error.code == 422
                    or re.search(r"\b422\b", str(error))):
                print("Top-up quote unavailable (422).", file=sys.stderr)
                raise SystemExit(22) from None
            raise SystemExit("Top-up quote failed.") from None
        quote["request_plan_sha256"] = sha(plan_path)
        if args.key_from_store:
            unavailable = {"empty", "quoted_empty", "no_data"}
            if any(task["status"] in unavailable or re.search(r"\b422\b", str(task.get("error", "")))
                   for task in quote["tasks"]):
                print("Top-up quote contains an unavailable request.", file=sys.stderr)
                raise SystemExit(22)
            if any(task["status"] != "quoted_nonempty" for task in quote["tasks"]):
                raise SystemExit("Top-up quote failed.")
        write_new(quote_path, quote)
        for task in quote["tasks"]:
            print(task["root"], task["request"]["schema"], task["status"], task.get("record_count"),
                  task.get("cost_usd"), "" if args.key_from_store else task.get("error", ""))
        print(f"Quote total USD {quote['quoted_total_usd']:.6f}; {quote_path}")
        return

    quote = read(quote_path)
    tasks = quote["tasks"]
    validate(tasks, start, end, roots)
    if quote["request_plan_sha256"] != sha(plan_path):
        raise SystemExit("Request plan changed since quote")
    if any(t["status"] != "quoted_nonempty" or t["hold_purchase"] or t["record_count"] <= 0
           or not math.isfinite(t["cost_usd"]) or t["cost_usd"] < 0 for t in tasks):
        raise SystemExit("Each request needs a complete, nonempty quote")
    if sum(t["cost_usd"] for t in tasks) > args.budget:
        raise SystemExit("Reviewed quote exceeds budget")
    plan = {"source_quote": str(quote_path), "source_quote_sha256": sha(quote_path), "tasks": tasks}
    try:
        write_new(execution_path, plan)
    except FileExistsError:
        if read(execution_path) != plan:
            raise SystemExit("Existing execution plan differs from reviewed quote") from None
    downloader = ([str(Path(__file__).resolve()), "--stored-download"] if args.key_from_store
                  else [str(BASE / "download_databento_plan.py")])
    try:
        subprocess.run([sys.executable, "-B", *downloader,
                        "--plan", str(execution_path), "--execute", "--max-cost-usd", str(args.budget)],
                       check=True, timeout=480)
    except subprocess.CalledProcessError as error:
        if args.key_from_store and error.returncode == 22:
            raise SystemExit(22) from None
        raise


if __name__ == "__main__":
    if sys.argv[1:2] == ["--stored-download"]:
        stored_download()
    else:
        main()
