"""Verify a downloaded top-up, append eligible bars, and rebuild continuous series offline."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from databento_topup import BASE, END, EXECUTION, ROOTS, START, read, validate

DATED = Path("data/dated_contracts/eligible_dated_contract_bars.csv.gz")
LATEST = DATED.with_name("eligible_dated_contract_bars_through_latest.csv.gz")
INDEX = Path("inventory/databento_dataset_index.csv")
BUILDER = Path(__file__).resolve().parents[2] / "src/data_prep/build_continuous_databento.py"
HOLIDAYS = ["2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07"]
KEY = ["instrument_id", "bar_interval_start_utc"]
OHLC = ["open", "high", "low", "close"]
DEFINITION = ["raw_symbol", "instrument_class", "exchange", "currency", "unit_of_measure",
              "unit_of_measure_qty", "min_price_increment", "display_factor", "activation",
              "expiration", "security_update_action"]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def csv(path):
    return pd.read_csv(path, dtype={"instrument_id": "string"}, low_memory=False,
                       float_precision="round_trip")


def utc(values):
    return pd.to_datetime(values, utc=True, format="mixed").astype("datetime64[ns, UTC]")


def eligible(root, bars, histories, daily_path, legacy):
    definitions = []
    provenance = []
    for path, frame in histories:
        d = frame[["instrument_id", *DEFINITION]].copy()
        d["metadata_known_at"] = pd.concat([utc(frame.ts_recv), utc(frame.ts_event)], axis=1).max(axis=1)
        d["metadata_source_csv_row"] = range(len(provenance), len(provenance) + len(d))
        provenance.extend((path, row) for row in range(2, len(d) + 2))
        for col in ("activation", "expiration"):
            d[col] = utc(d[col])
        definitions.append(d)
    b = bars.copy()
    b["bar_source_csv_row"] = range(2, len(b) + 2)
    b["bar_interval_start_utc"] = utc(b.ts_event)
    b["bar_interval_end_utc"] = b.bar_interval_start_utc + pd.Timedelta(days=1)
    j = legacy.join_asof(b, pd.concat(definitions, ignore_index=True))
    for col in ("metadata_known_at", *DEFINITION):
        if col not in j:
            j[col] = pd.NaT if col in ("metadata_known_at", "expiration", "activation") else None
    prices = j[OHLC].apply(pd.to_numeric, errors="coerce")
    volume = pd.to_numeric(j.volume, errors="coerce")
    j["product_root"] = j["strategy_root"] = root
    j["delivery_month"] = [legacy.maturity(root, s, e) for s, e in zip(j.raw_symbol, j.expiration)]
    checks = {
        "metadata_available_asof_bar_end": j.metadata_known_at.notna(),
        "source_price_and_volume_valid": (np.isfinite(prices).all(axis=1) & prices.gt(0).all(axis=1)
            & prices.high.eq(prices.max(axis=1)) & prices.low.eq(prices.min(axis=1))
            & np.isfinite(volume) & volume.ge(0)),
        "is_dated_outright": j.instrument_class.eq("F") & j.delivery_month.notna(),
        "not_expired_at_bar_start": j.expiration.gt(j.bar_interval_start_utc),
        "on_exchange_publisher_candidate": j.publisher_id.eq(1),
    }
    for col, ok in checks.items():
        j[col] = ok
    j["basic_research_eligible"] = pd.DataFrame(checks).fillna(False).all(axis=1)
    j["price_filled"] = j["price_adjusted"] = j["ready_for_original_engine"] = False
    good = j[j.basic_research_eligible].copy()
    sources = [provenance[int(i)] for i in good.metadata_source_csv_row]
    good["source_daily_file"] = daily_path
    good["source_definition_file"] = [p for p, _ in sources]
    good["metadata_source_csv_row"] = [row for _, row in sources]
    if good.duplicated(KEY).any():
        raise ValueError(f"{root}: duplicate eligible instrument/date")
    audit = {"raw_bars": len(j), "eligible_bars": len(good),
             "publisher_counts": {str(p): int(n) for p, n in j.publisher_id.value_counts().items()},
             "rejections": {col: int((~ok.fillna(False)).sum()) for col, ok in checks.items()}}
    return good, audit


def append_checked(root, old, new, start, end):
    old = old.copy()
    old[KEY[1]] = utc(old[KEY[1]])
    lo, hi = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
    if new.empty or not new[KEY[1]].between(lo, hi, inclusive="left").all():
        raise ValueError(f"{root}: empty top-up or bars outside request")
    seam = old[KEY[1]].max()
    if seam < lo or seam >= hi:
        raise ValueError(f"{root}: base does not overlap top-up at seam")
    compare = ["publisher_id", *OHLC, "volume", *DEFINITION[:-1], "delivery_month"]
    a = old[old[KEY[1]].ge(lo)].set_index(KEY)[compare].sort_index()
    b = new[new[KEY[1]].le(seam)].set_index(KEY)[compare].sort_index()
    for frame in (a, b):
        for col in ("expiration", "activation"):
            frame[col] = utc(frame[col])
    try:
        pd.testing.assert_frame_equal(a, b, check_exact=True, check_dtype=False)
    except AssertionError as exc:
        raise ValueError(f"{root}: overlap differs\n{exc}") from exc

    expected = pd.bdate_range(lo, hi, inclusive="left").difference(pd.to_datetime(HOLIDAYS, utc=True))
    missing = expected.difference(pd.DatetimeIndex(new[KEY[1]].unique()))
    if len(missing):
        raise ValueError(f"{root}: missing product weekdays {missing.strftime('%Y-%m-%d').tolist()}")
    append = new[new[KEY[1]].gt(seam)]
    return append, {"overlap_rows": len(a), "appended_rows": len(append),
                    "last_eligible_date": str(new[KEY[1]].max().date())}


def verified(receipt, base, sha):
    path = base / receipt["path"]
    if sha(path) != receipt["sha256_compressed"]:
        raise ValueError(f"Receipt checksum mismatch for {path}")
    frame = csv(path)
    if not receipt["record_count_matches_quote"] or len(frame) != receipt["record_count"]:
        raise ValueError(f"Receipt count mismatch for {path}")
    return receipt["path"], frame


def ingest(base, execution, start=START, end=END):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(base))
    from download_databento_plan import artifacts, cached, sha
    import download_databento_plan as downloader

    legacy = module("legacy_dated", base / "build_dated_contract_dataset.py")
    builder = module("continuous_builder", BUILDER)
    plan = read(execution)
    quote = Path(plan["source_quote"])
    if sha(quote) != plan["source_quote_sha256"] or read(quote)["tasks"] != plan["tasks"]:
        raise ValueError("Execution and reviewed quote disagree")
    validate(plan["tasks"], start, end)
    if (base / LATEST).exists() or (base / "continuous_latest").exists():
        raise FileExistsError("Latest output already exists")
    index = csv(base / INDEX).set_index("databento_root")
    old = csv(base / DATED)
    inputs = {str(p): sha(base / p) for p in (DATED, INDEX, Path("dataset_description.json"))}
    inputs[str(execution)] = sha(execution)
    inputs[str(quote)] = sha(quote)
    report = {"start": start, "end_exclusive": end, "input_sha256": inputs, "products": {}}
    added = []
    with TemporaryDirectory(prefix="databento_topup_", dir=base) as temporary:
        stage = Path(temporary)
        (stage / DATED.parent).mkdir(parents=True)
        (stage / INDEX.parent).mkdir()
        (stage / "dataset_description.json").write_bytes((base / "dataset_description.json").read_bytes())
        for root in ROOTS:
            frames = {}
            for task in (t for t in plan["tasks"] if t["root"] == root):
                paths = artifacts(task)
                # The legacy downloader anchors its artifacts to its own location.
                paths = {k: base / p.relative_to(downloader.HERE) for k, p in paths.items()}
                receipt = cached(task, paths)
                if receipt is None:
                    raise ValueError(f"{root}: missing {task['request']['schema']} receipt")
                if receipt["record_count"] != task["record_count"]:
                    raise ValueError(f"{root}: receipt count disagrees with reviewed quote")
                path, frame = verified(receipt, base, sha)
                inputs[path] = receipt["sha256_compressed"]
                inputs[paths["receipt"].relative_to(base).as_posix()] = sha(paths["receipt"])
                frames[task["request"]["schema"]] = path, frame
            historic = index.loc[root, "raw_definition_path"]
            historic_file = base / historic
            historic_receipt_path = historic_file.with_name(historic_file.name.removesuffix(".csv.gz") + ".receipt.json")
            historic_receipt = read(historic_receipt_path)
            old_path, old_defs = verified(historic_receipt, base, sha)
            if old_path != historic:
                raise ValueError(f"{root}: historical definition path disagrees with index")
            inputs[historic] = historic_receipt["sha256_compressed"]
            inputs[historic_receipt_path.relative_to(base).as_posix()] = sha(historic_receipt_path)
            histories = [(historic, old_defs), frames["definition"]]
            daily_path, daily = frames["ohlcv-1d"]
            good, audit = eligible(root, daily, histories, daily_path, legacy)
            append, seam = append_checked(root, old[old.product_root.eq(root)], good, start, end)
            added.append(append)
            report["products"][root] = {**audit, **seam}
            # Use both histories to support the continuous builder's earliest-observed chain.
            defs = f"inventory/{root}_combined_definitions.csv.gz"
            pd.concat([frame for _, frame in histories], ignore_index=True).to_csv(stage / defs, index=False)
            index.loc[root, "raw_definition_path"] = defs
        combined = pd.concat([old, *[b[old.columns] for b in added]], ignore_index=True)
        combined.to_csv(stage / DATED, index=False, compression={"method": "gzip", "mtime": 0})
        index.to_csv(stage / INDEX)
        run = stage / "continuous_latest"
        builder.build(stage, run)
        # Keep the merged definition sources addressed by multipliers.csv with the build.
        (stage / "inventory").rename(run / "inventory")
        summary_path = run / "build_report.json"
        summary = read(summary_path)
        summary["output_path"] = str(base / run.name)
        summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        report["combined_rows"] = len(combined)
        report["output_sha256"] = {LATEST.as_posix(): sha(stage / DATED)}
        report["output_sha256"].update({p.relative_to(stage).as_posix(): sha(p)
                                        for p in sorted(run.rglob("*")) if p.is_file()})
        (run / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        os.link(stage / DATED, base / LATEST)
        try:
            run.rename(base / run.name)
        except OSError:
            (base / LATEST).unlink()
            raise
    print(f"Published {len(combined):,} eligible rows and {base / 'continuous_latest/manifest.json'}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    ingest(BASE, EXECUTION)
