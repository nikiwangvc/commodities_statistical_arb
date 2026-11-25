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
from databento_topup import BASE, PLAN, ROOTS, build_quote, read, validate
from ingest_topup import BUILDER, DATED, INDEX, LATEST, append_checked, csv, ingest, module, utc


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

        report = build_quote(tasks, None, SimpleNamespace(request_json=resolve, quote_one=quote))
        validate(report["tasks"], "2026-04-10", "2026-11-25")
        self.assertEqual(report["quoted_total_usd"], 0.75)

    def test_holdout(self):
        sys.path.insert(0, str(BASE))
        import download_databento_plan as downloader

        original = csv(BASE / DATED)
        date = utc(original.bar_interval_start_utc)
        # Twenty days held out, with March 20 as the last base trading day.
        start, end = "2026-03-20", "2026-04-11"
        cutoff = pd.Timestamp("2026-03-22", tz="UTC")
        tasks = read(PLAN)["tasks"]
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
            for task in tasks:
                root, req = task["root"], task["request"]
                req.update(start=start + "T00:00:00Z", end=end + "T00:00:00Z")
                definition = index.loc[root, "raw_definition_path"]
                if req["schema"] == "definition":
                    (stage / definition).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(BASE / definition, stage / definition)
                    shutil.copyfile(receipt_path(BASE / definition), receipt_path(stage / definition))
                    frame = csv(BASE / definition)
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
            quote = stage / "quote.json"
            write(quote, {"tasks": tasks})
            execution = stage / "execution.json"
            write(execution, {"source_quote": str(quote), "source_quote_sha256": digest(quote), "tasks": tasks})
            report = ingest(stage, execution, start, end)
            self.assertEqual(digest(stage / DATED), unchanged)
            self.assertEqual(report["combined_rows"], len(original))
            self.assertEqual(sum(p["appended_rows"] for p in report["products"].values()),
                             int((target & date.ge(cutoff)).sum()))
            combined = csv(stage / LATEST)
            keys = ["product_root", "bar_interval_start_utc", "instrument_id", "publisher_id"]
            values = keys + ["raw_symbol", "open", "high", "low", "close", "volume"]
            pd.testing.assert_frame_equal(original[values].sort_values(keys).reset_index(drop=True),
                                          combined[values].sort_values(keys).reset_index(drop=True),
                                          check_exact=True)
            run = stage / "continuous_latest"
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
