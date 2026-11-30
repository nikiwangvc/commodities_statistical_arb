"""Verify a downloaded top-up, append eligible bars, and rebuild continuous series offline."""
import argparse
from contextlib import contextmanager
from datetime import date
import importlib.util
import json
import os
import shutil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

if __package__:
    from . import databento_topup as topup
else:
    import databento_topup as topup

DATED, LATEST = topup.DATED, topup.LATEST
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


class DailyDataUnavailable(ValueError):
    """The requested range lacks one or more expected daily bars."""


def append_checked(root, old, new, start, end, closed_dates=()):
    old = old.assign(**{KEY[1]: utc(old[KEY[1]])})
    new = new.assign(**{KEY[1]: utc(new[KEY[1]])})
    lo, hi = pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC")
    if new.empty or not new[KEY[1]].between(lo, hi, inclusive="left").all():
        raise ValueError(f"{root}: empty top-up or bars outside request")
    seam = old[KEY[1]].max()
    if pd.isna(seam) or seam < lo or seam >= hi:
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

    expected = pd.bdate_range(lo, hi, inclusive="left").difference(pd.to_datetime([*HOLIDAYS, *closed_dates], utc=True))
    missing = expected.difference(pd.DatetimeIndex(new[KEY[1]].unique()))
    if len(missing):
        raise DailyDataUnavailable(f"{root}: missing product weekdays {missing.strftime('%Y-%m-%d').tolist()}")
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


@contextmanager
def publication_lock(base):
    lock = base / topup.POINTER.with_suffix(".lock")
    with lock.open("x", encoding="utf-8"):
        pass
    try:
        yield
    finally:
        lock.unlink()


def ingest(base, execution, start, end, roots=topup.ROOTS, closed_dates=()):
    with publication_lock(base):
        return publish(base, execution, start, end, roots, closed_dates)


def publish(base, execution, start, end, roots, closed_dates):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(base))
    from download_databento_plan import artifacts, cached, sha
    import download_databento_plan as downloader

    legacy = module("legacy_dated", base / "build_dated_contract_dataset.py")
    builder = module("continuous_builder", BUILDER)
    plan = topup.read(execution)
    quote = Path(plan["source_quote"])
    if sha(quote) != plan["source_quote_sha256"] or topup.read(quote)["tasks"] != plan["tasks"]:
        raise ValueError("Execution and reviewed quote disagree")
    topup.validate(plan["tasks"], start, end, roots)
    tag = topup.scope_tag(start, end, roots)
    dated = DATED.with_name(f"eligible_dated_contract_bars_through_{tag}.csv.gz")
    continuous = Path(f"continuous_{tag}")
    if (base / dated).exists() or (base / continuous).exists():
        raise FileExistsError(f"Top-up output already exists for {tag}")
    source = topup.current_bars(base)
    legacy_manifest = base / "continuous_latest/manifest.json"
    prior = topup.read(base / topup.POINTER) if (base / topup.POINTER).exists() else {}
    histories_by_root = prior.get("definition_sources", {})
    if not prior and source.name == LATEST.name and legacy_manifest.exists():
        for rel in topup.read(legacy_manifest)["input_sha256"]:
            path = Path(rel)
            if path.name.startswith("definition_") and path.name.endswith(".csv.gz"):
                histories_by_root.setdefault(path.parent.name, []).append(rel)
    index = csv(base / INDEX).set_index("databento_root")
    old = csv(source)
    inputs = {str(p): sha(base / p) for p in (source.relative_to(base), INDEX, Path("dataset_description.json"))}
    all_roots = set(builder.SYMS) | set(roots)
    for root in all_roots:
        historical = index.loc[root, "raw_definition_path"]
        histories_by_root[root] = list(dict.fromkeys([historical, *histories_by_root.get(root, [])]))
    inputs[str(execution)] = sha(execution)
    inputs[str(quote)] = sha(quote)
    report = {"start": start, "end_exclusive": end, "input_sha256": inputs, "products": {},
              "closed_dates": list(closed_dates)}
    pointer = {"dated_bars": dated.as_posix(), "continuous": continuous.as_posix(),
               "definition_sources": histories_by_root}
    added = []
    with TemporaryDirectory(prefix="databento_topup_", dir=base) as temporary:
        stage = Path(temporary)
        (stage / DATED.parent).mkdir(parents=True)
        (stage / INDEX.parent).mkdir()
        (stage / "dataset_description.json").write_bytes((base / "dataset_description.json").read_bytes())
        for root in sorted(all_roots):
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
            histories = []
            for historic in histories_by_root[root]:
                historic_file = base / historic
                receipt_path = historic_file.with_name(
                    historic_file.name.removesuffix(".csv.gz") + ".receipt.json")
                receipt = topup.read(receipt_path)
                old_path, old_defs = verified(receipt, base, sha)
                if old_path != historic:
                    raise ValueError(f"{root}: historical definition path disagrees with receipt")
                inputs[historic] = receipt["sha256_compressed"]
                inputs[receipt_path.relative_to(base).as_posix()] = sha(receipt_path)
                histories.append((historic, old_defs))
            if root in roots:
                definition_path, _ = frames["definition"]
                if definition_path not in histories_by_root[root]:
                    histories.append(frames["definition"])
                    histories_by_root[root].append(definition_path)
                daily_path, daily = frames["ohlcv-1d"]
                good, audit = eligible(root, daily, histories, daily_path, legacy)
                append, seam = append_checked(root, old[old.product_root.eq(root)], good, start, end, closed_dates)
                added.append(append)
                report["products"][root] = {**audit, **seam}
            # Use both histories to support the continuous builder's earliest-observed chain.
            defs = f"inventory/{root}_combined_definitions.csv.gz"
            pd.concat([frame for _, frame in histories], ignore_index=True).to_csv(stage / defs, index=False)
            index.loc[root, "raw_definition_path"] = defs
        combined = pd.concat([old, *[b[old.columns] for b in added]], ignore_index=True)
        combined.to_csv(stage / DATED, index=False, compression={"method": "gzip", "mtime": 0})
        index.to_csv(stage / INDEX)
        run = stage / continuous
        builder.build(stage, run)
        # Keep the merged definition sources addressed by multipliers.csv with the build.
        (stage / "inventory").rename(run / "inventory")
        summary_path = run / "build_report.json"
        summary = topup.read(summary_path)
        summary["output_path"] = str(base / run.name)
        summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        report["combined_rows"] = len(combined)
        report["output_sha256"] = {dated.as_posix(): sha(stage / DATED)}
        report["output_sha256"].update({p.relative_to(stage).as_posix(): sha(p)
                                        for p in sorted(run.rglob("*")) if p.is_file()})
        (run / "manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        pointer_tmp = stage / "latest.json"
        topup.write_new(pointer_tmp, pointer)
        os.link(stage / DATED, base / dated)
        try:
            run.rename(base / continuous)
        except OSError:
            (base / dated).unlink()
            raise
        try:
            pointer_tmp.replace(base / topup.POINTER)
        except OSError:
            shutil.move(base / continuous, run)
            (base / dated).unlink()
            raise
    print(f"Published {len(combined):,} eligible rows and {base / continuous / 'manifest.json'}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--current-bars", action="store_true", help="Print the active dated-bars path")
    mode.add_argument("--last-date", action="store_true", help="Print the active dated-bars seam date")
    topup.scope_args(parser)
    parser.add_argument("--closed-date", type=date.fromisoformat, action="append", default=[],
                        help="Verified closed weekday for all selected products; repeat as needed")
    parser.add_argument("--automation", action="store_true", help="Exit 22 when requested daily bars are missing")
    args = parser.parse_args()
    if args.current_bars:
        print(topup.current_bars(topup.BASE))
    elif args.last_date:
        print(topup.last_date(topup.current_bars(topup.BASE)))
    else:
        start, end, roots = topup.scope(args)
        _, _, execution = topup.paths(topup.BASE, start, end, roots)
        try:
            ingest(topup.BASE, execution, start, end, roots, [day.isoformat() for day in args.closed_date])
        except DailyDataUnavailable as error:
            if not args.automation:
                raise
            print(error, file=sys.stderr)
            raise SystemExit(22) from None
