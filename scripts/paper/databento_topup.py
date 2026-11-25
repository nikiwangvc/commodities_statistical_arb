"""Quote the fixed top-up scope or execute the reviewed quote with the legacy downloader."""
import argparse
import getpass
import json
from pathlib import Path
import re
import subprocess
import sys

BASE = Path("C:/CU/IEOR 4511/pdf14_collection_work")
PLAN = BASE / "inventory/databento_topup_20261125_plan.json"
QUOTE = PLAN.with_name("databento_topup_20261125_quote.json")
EXECUTION = PLAN.with_name("databento_topup_20261125_execution.json")
ROOTS = ("CB", "CSC", "ZO")
SCHEMAS = ("definition", "ohlcv-1d")
START = "2026-04-10"
END = "2026-11-25"
CAP = 2.0


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate(tasks, start, end):
    if len(tasks) != 6 or {(t["root"], t["request"]["schema"]) for t in tasks} != {
        (root, schema) for root in ROOTS for schema in SCHEMAS
    }:
        raise ValueError("Expected both schemas for CB, CSC and ZO")
    for task in tasks:
        root, req = task["root"], task["request"]
        pattern = re.escape(root) + r"[FGHJKMNQUVXZ]\d{1,2}"
        if (req["dataset"], req["stype_in"], req["start"], req["end"]) != (
            "GLBX.MDP3", "raw_symbol", start + "T00:00:00Z", end + "T00:00:00Z"
        ) or not all(re.fullmatch(pattern, s) for s in req["symbols"].split(",")):
            raise ValueError(f"Unexpected request scope for {root}")


def build_quote(tasks, key, api):
    resolved = {}
    for root in ROOTS:
        response = api.request_json(key, "symbology.resolve", {
            "dataset": "GLBX.MDP3", "symbols": root + ".FUT", "stype_in": "parent",
            "stype_out": "instrument_id", "start_date": START, "end_date": END,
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--quote", action="store_true")
    mode.add_argument("--execute", action="store_true")
    parser.add_argument("--budget", type=float)
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(BASE))
    import quote_databento_missing as api
    from download_databento_plan import sha

    if args.quote:
        tasks = read(PLAN)["tasks"]
        validate(tasks, START, END)
        if QUOTE.exists():
            raise SystemExit(f"Quote already exists at {QUOTE}; archive it before obtaining a new quote")
        key = getpass.getpass("Databento API key (hidden; memory only): ").strip()
        if not key.startswith("db-") or any(c.isspace() for c in key):
            raise SystemExit("Invalid API key format")
        quote = build_quote(tasks, key, api)
        quote["request_plan_sha256"] = sha(PLAN)
        with QUOTE.open("x", encoding="utf-8") as out:
            json.dump(quote, out, indent=2)
        for t in quote["tasks"]:
            print(t["root"], t["request"]["schema"], t["status"], t.get("record_count"),
                  t.get("cost_usd"), t.get("error", ""))
        print(f"Quote total USD {quote['quoted_total_usd']:.6f}; {QUOTE}")
        return

    if args.budget is None or not 0 < args.budget <= CAP:
        parser.error("--execute requires --budget greater than zero and at most 2")
    quote = read(QUOTE)
    tasks = quote["tasks"]
    validate(tasks, START, END)
    if quote["request_plan_sha256"] != sha(PLAN):
        raise SystemExit("Request plan changed since quote")
    if any(t["status"] != "quoted_nonempty" or t["hold_purchase"] for t in tasks):
        raise SystemExit("Each request needs a complete, nonempty quote")
    if sum(t["cost_usd"] for t in tasks) > args.budget:
        raise SystemExit("Reviewed quote exceeds budget")
    plan = {"source_quote": str(QUOTE), "source_quote_sha256": sha(QUOTE), "tasks": tasks}
    try:
        with EXECUTION.open("x", encoding="utf-8") as out:
            json.dump(plan, out, indent=2)
    except FileExistsError:
        if read(EXECUTION) != plan:
            raise SystemExit("Existing execution plan differs from reviewed quote") from None
    subprocess.run([sys.executable, "-B", str(BASE / "download_databento_plan.py"),
                    "--plan", str(EXECUTION), "--execute", "--max-cost-usd", str(args.budget)],
                   check=True)


if __name__ == "__main__":
    main()
