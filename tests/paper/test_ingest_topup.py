"""Offline integration test using the last 20 UTC calendar days of real archived bars."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import pandas as pd

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/paper"))
from databento_topup import (BASE, DEFAULT_ROOTS, POINTER, ROOTS, build_quote, current_bars,
                            last_date, read, request_plan, validate)
from ingest_topup import BUILDER, DATED, DEFINITION, INDEX, KEY, LATEST, OHLC, append_checked, csv, ingest, module, utc


PLAN = BASE / "inventory/databento_topup_20261125_plan.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def receipt_path(path):
    return path.with_name(path.name.removesuffix(".csv.gz") + ".receipt.json")


class TopupTest(unittest.TestCase):
    def test_quote_scope(self):
        tasks = read(PLAN)["tasks"]

        def resolve(_, endpoint, params):
            self.assertEqual(endpoint, "symbology.resolve")
            root = params["symbols"].split(".")[0]
            return {"result": {root + "H26": [], root + "H26-H27": [], root + "Z26": []}}

        def quote(_, task, request):
            self.assertEqual(request["symbols"], task["root"] + "H26," + task["root"] + "Z26")
            return {**task, "request": request, "cost_usd": 0.125}

        report = build_quote(tasks, None, SimpleNamespace(request_json=resolve, quote_one=quote),
                             "2026-04-10", "2026-11-25")
        validate(report["tasks"], "2026-04-10", "2026-11-25")
        self.assertEqual(report["quoted_total_usd"], 0.75)

    def test_synthetic_incremental_seam(self):
        dates = pd.date_range("2026-11-23", periods=5, tz="UTC")

        columns = {"instrument_id": "42", "publisher_id": 1, "volume": 3,
                   "delivery_month": "2027-01", **dict.fromkeys(OHLC, 1.55),
                   **dict.fromkeys(DEFINITION, "sample")}
        columns.update(expiration="2027-01-31", activation="2026-01-01")
        bars = pd.DataFrame([{**columns, KEY[1]: date} for date in dates])
        bars[KEY[1]] = utc(bars[KEY[1]])
        first, _ = append_checked("CSC", bars.iloc[:2], bars.iloc[1:3],
                                  "2026-11-24", "2026-11-26")
        current = pd.concat([bars.iloc[:2], first])
        second, audit = append_checked("CSC", current, bars.iloc[2:],
                                       "2026-11-25", "2026-11-28")
        pd.testing.assert_frame_equal(pd.concat([current, second]), bars)
        self.assertEqual(audit["overlap_rows"], 1)
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            (base / LATEST.parent).mkdir(parents=True)
            current.to_csv(base / LATEST, index=False)
            self.assertEqual(last_date(current_bars(base)).isoformat(), "2026-11-25")

    def test_dynamic_quote_defaults(self):
        start, end = "2026-11-24", "2026-11-30"
        roots = ("CB", "CSC")
        tasks = request_plan(start, end, roots)["tasks"]

        def resolve(_, endpoint, params):
            self.assertEqual((params["start_date"], params["end_date"]), (start, end))
            return {"result": {params["symbols"].split(".")[0] + "F7": []}}

        def quote(_, task, request):
            return {**task, "request": request, "cost_usd": 0.125}

        report = build_quote(tasks, None, SimpleNamespace(request_json=resolve, quote_one=quote), start, end)
        validate(report["tasks"], start, end, roots)
        self.assertEqual(report["quoted_total_usd"], 0.5)

    def test_holdout(self):
        sys.path.insert(0, str(BASE))
        import download_databento_plan as downloader

        original = csv(BASE / DATED)
        date = utc(original.bar_interval_start_utc)
        # Twenty days held out, with March 20 as the last base trading day.
        start, end = "2026-03-20", "2026-04-11"
        cutoff = pd.Timestamp("2026-03-22", tz="UTC")
        index = csv(BASE / INDEX).set_index("databento_root")
        with TemporaryDirectory() as temporary:
            stage = Path(temporary)
            for path in (INDEX, Path("dataset_description.json"), Path("build_dated_contract_dataset.py")):
                (stage / path).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(BASE / path, stage / path)
            (stage / DATED).parent.mkdir(parents=True)
            target = original.product_root.isin(ROOTS)
            original[~target | date.lt(cutoff)].to_csv(stage / DATED, index=False)
            unchanged = digest(stage / DATED)

            def prepare(window_start, window_end, roots):
                tasks = [task for task in read(PLAN)["tasks"] if task["root"] in roots]
                for task in tasks:
                    stage_task(task, window_start, window_end)
                if "ZO" not in roots:
                    stage_definitions("ZO")
                quote = stage / f"quote_{window_end}.json"
                write(quote, {"tasks": tasks})
                execution = stage / f"execution_{window_end}.json"
                write(execution, {"source_quote": str(quote), "source_quote_sha256": digest(quote), "tasks": tasks})
                return execution

            def stage_definitions(root):
                definition = index.loc[root, "raw_definition_path"]
                (stage / definition).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(BASE / definition, stage / definition)
                shutil.copyfile(receipt_path(BASE / definition), receipt_path(stage / definition))
                return csv(BASE / definition)

            def stage_task(task, start, end):
                root, req = task["root"], task["request"]
                req.update(start=start + "T00:00:00Z", end=end + "T00:00:00Z")
                if req["schema"] == "definition":
                    frame = stage_definitions(root)
                    frame = frame[utc(frame.ts_recv).ge(pd.Timestamp(start, tz="UTC"))]
                else:
                    frame = csv(BASE / index.loc[root, "raw_ohlcv_path"])
                    ts = utc(frame.ts_event)
                    frame = frame[ts.ge(pd.Timestamp(start, tz="UTC")) & ts.lt(pd.Timestamp(end, tz="UTC"))]
                path = stage / downloader.artifacts(task)["data"].relative_to(BASE)
                path.parent.mkdir(parents=True, exist_ok=True)
                task["record_count"] = len(frame)
                frame.to_csv(path, index=False)
                write(receipt_path(path), dict(path=path.relative_to(stage).as_posix(), request=req,
                      record_count_matches_quote=True, record_count=len(frame),
                      sha256_compressed=digest(path)))
            first_end = "2026-04-01"
            first = ingest(stage, prepare(start, first_end, DEFAULT_ROOTS), start, first_end, DEFAULT_ROOTS)
            first_path = current_bars(stage)
            first_hash = digest(first_path)
            first_run = stage / read(stage / POINTER)["continuous"]
            first_series_hash = digest(first_run / "CB.csv")
            self.assertEqual(first["products"]["CB"]["last_eligible_date"], "2026-03-31")
            self.assertNotIn("ZO", first["products"])
            # Start from the older ZO seam when adding it to the second purchase.
            execution = prepare(start, end, ROOTS)
            report = ingest(stage, execution, start, end)
            self.assertEqual(digest(first_run / "CB.csv"), first_series_hash)
            self.assertEqual(digest(first_path), first_hash)
            self.assertNotEqual(current_bars(stage), first_path)
            self.assertEqual(digest(stage / DATED), unchanged)
            self.assertEqual(report["combined_rows"], len(original))
            self.assertEqual(sum(p["appended_rows"] for result in (first, report)
                                 for p in result["products"].values()),
                             int((target & date.ge(cutoff)).sum()))
            pointer = read(stage / POINTER)
            combined = csv(current_bars(stage))
            keys = ["product_root", "bar_interval_start_utc", "instrument_id", "publisher_id"]
            values = keys + ["raw_symbol", "open", "high", "low", "close", "volume"]
            pd.testing.assert_frame_equal(original[values].sort_values(keys).reset_index(drop=True),
                                          combined[values].sort_values(keys).reset_index(drop=True),
                                          check_exact=True)
            run = stage / pointer["continuous"]
            baseline = stage / "baseline"
            module("baseline_builder", BUILDER).build(BASE, baseline)
            for root in ROOTS:
                for series in (root, root + "2"):
                    self.assertEqual(digest(run / f"{series}.csv"), digest(baseline / f"{series}.csv"))
            for path, checksum in report["output_sha256"].items():
                self.assertEqual(digest(stage / path), checksum)
            old = original[original.product_root.eq("CB") & date.lt(cutoff)]
            new = original[original.product_root.eq("CB") & date.ge(pd.Timestamp(start, tz="UTC"))].copy()
            new["bar_interval_start_utc"] = utc(new.bar_interval_start_utc)
            missing = new.bar_interval_start_utc.ne(pd.Timestamp("2026-04-08", tz="UTC"))
            with self.assertRaisesRegex(ValueError, "missing product weekdays"):
                append_checked("CB", old, new[missing], start, end)
            new.loc[new.index[0], "close"] += 1
            with self.assertRaisesRegex(ValueError, "overlap differs"):
                append_checked("CB", old, new, start, end)
            with self.assertRaises(FileExistsError):
                ingest(stage, execution, start, end)


if __name__ == "__main__":
    unittest.main()
