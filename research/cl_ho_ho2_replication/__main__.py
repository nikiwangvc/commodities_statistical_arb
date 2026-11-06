"""Stage one fixed experiment for a pair and run the NautilusTrader backtest exactly once.

    python3 -B -m research.cl_ho_ho2_replication cl_ho
    python3 -B -m research.cl_ho_ho2_replication ho_ho2

Reads data/future/prices_cl_ho_ho2/<SYM>.csv (verified against its build report),
stages 199 warm-up + evaluation observations, records a manifest with checksums of
every repo file, runs ./single_lag.py once, and checks nothing outside the output
folder changed. No parameter search, downloads or broker connections.
"""
import csv
import datetime as dt
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PRICES = ROOT / "data/future/prices_cl_ho_ho2"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_config(name):
    config = json.loads((HERE / "configs" / f"{name}.json").read_text())
    return config, ROOT / config["output_dir"]


def protected_hashes(out):
    return {str(p.relative_to(ROOT)): sha(p)
            for top in ("src", "scripts", "research", "data", "doc") if (ROOT / top).exists()
            for p in (ROOT / top).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and not p.is_relative_to(out)}


def main(name):
    import pandas as pd

    config, out = load_config(name)
    params = json.loads((ROOT / "src/config/backtest_params_future.json").read_text())
    params.update(config["parameter_overrides"])
    assert params["in_sample"] == 200 and params["out_of_sample"] == 50
    assert params["entry_z"] == 2 and params["stop_loss_z"] == 4
    protected = protected_hashes(out)
    out.mkdir(parents=True, exist_ok=False)
    inputs = out / "inputs"
    inputs.mkdir()

    frames, details, columns = {}, {}, None
    for symbol in config["assets"]:
        source = PRICES / f"{symbol}.csv"
        report = json.loads((PRICES / "audit" / symbol.rstrip("2") / "validation_report.json").read_text())
        assert report["all_checks_passed"] and all(t["exact_prefix_match"] for t in report["prefix_invariance_tests"])
        assert sha(source) == report["output_sha256"][f"{symbol}.csv"], f"{source} differs from its build"
        with source.open(newline="") as fh:
            reader = csv.DictReader(fh)
            columns, rows = reader.fieldnames, list(reader)
        frames[symbol] = {r["date"]: r for r in rows}
        details[symbol] = dict(source_path=str(source.relative_to(ROOT)), source_sha256=sha(source), source_rows=len(rows))
    common = sorted(set.intersection(*(set(f) for f in frames.values())))
    weekdays = [d for d in common if dt.date.fromisoformat(d).weekday() < 5]
    history = [d for d in weekdays if d < config["evaluation_start"]]
    evaluation = [d for d in weekdays if config["evaluation_start"] <= d <= config["evaluation_end"]]
    warm = params["in_sample"] - 1
    assert len(history) >= warm, "Not enough warm-up observations"
    staged = history[-warm:] + evaluation
    assert staged[warm] == evaluation[0]
    for symbol in config["assets"]:
        target = inputs / f"{symbol}.csv"
        with target.open("x", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns)
            writer.writeheader()
            writer.writerows(frames[symbol][d] for d in staged)      # source strings kept verbatim
        in_eval = [d for d in frames[symbol] if config["evaluation_start"] <= d <= config["evaluation_end"]]
        details[symbol].update(
            staged_sha256=sha(target), staged_rows=len(staged), warmup_rows=warm, warmup_start=staged[0],
            warmup_end=history[-1], evaluation_rows=len(evaluation), evaluation_start=evaluation[0],
            evaluation_end=evaluation[-1],
            sunday_rows_excluded_in_evaluation=sum(dt.date.fromisoformat(d).weekday() == 6 for d in in_eval),
            rows_without_partner_in_evaluation=sum(d not in common for d in in_eval))
    planned = [dict(estimation_start=staged[i - warm], estimation_end=staged[i], estimation_observations=params["in_sample"],
                    trading_start=staged[i], trading_end=staged[min(i + 49, len(staged) - 1)],
                    trading_observations=min(50, len(staged) - i)) for i in range(warm, len(staged), 50)]
    pd.DataFrame(planned).to_csv(out / "planned_walk_forward.csv", index=False)
    (out / "params_used.json").write_text(json.dumps(params, indent=2) + "\n")
    shutil.copyfile(HERE / "configs" / f"{name}.json", out / "config_used.json")
    packages = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions())
    (out / "requirements-installed.txt").write_text("\n".join(packages) + "\n")
    cache = Path(os.environ.get("TMPDIR", "/tmp")) / f"mpl_cache_{name}"
    cache.mkdir(exist_ok=True)
    os.environ["MPLCONFIGDIR"] = str(cache)            # keep matplotlib scratch files out of the repo

    from src.engine.data.loader import create_futures_instrument
    from nautilus_trader.model.objects import Price, Quantity
    units = []
    for symbol, mult in zip(config["assets"], config["multipliers"]):
        value = create_futures_instrument(symbol, mult, size_prec=0).notional_value(
            Quantity.from_str("1"), Price.from_str("2.500000")).as_double()
        assert abs(value - 2.5 * mult) < 1e-6, (symbol, value)
        units.append(dict(symbol=symbol, multiplier=mult, notional_at_price_2_5=value))

    manifest = dict(backtest_runs=0, completed=False, protocol_fixed_before_run=True, pair=config["pair"],
                    input_details=details, parameters=params, common_weekday_observations=len(weekdays),
                    protected_sha256=protected, unit_checks=units, reported_reference=config["reported_reference"],
                    research_sha256={str(p.relative_to(ROOT)): sha(p) for p in HERE.rglob("*")
                                     if p.is_file() and "__pycache__" not in p.parts},
                    report_sha256=sha(ROOT / "doc/Portfolio Strategy Performance Report.pdf"),
                    data_downloaded=False, broker_connected=False)
    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        handlers=[logging.FileHandler(out / "run.log"), logging.StreamHandler()])
    from .single_lag import run_single_lag
    manifest.update(backtest_runs=1, run_started=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    result = run_single_lag(lag_name=config["lag_name"], assets=config["assets"], coint_vec=[],
                            multipliers=config["multipliers"], params=params, prices_dir=str(inputs),
                            output_dir=str(out / "native"), initial_cash=config["initial_reference_capital"],
                            integer_qty=True, log_price=False)
    assert result and not result["equity"].empty
    (out / "native/signals.json").write_text(json.dumps(result["signals"], default=str, indent=2) + "\n")
    (out / "native/returned_metrics.json").write_text(json.dumps(result["metrics"], default=str, indent=2) + "\n")
    assert protected == protected_hashes(out), "A file outside the output folder changed during the run"
    manifest.update(completed=True, repo_code_and_inputs_unchanged=True)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print("One NautilusTrader run saved:", out)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not (HERE / "configs" / f"{sys.argv[1]}.json").exists():
        sys.exit("usage: python3 -B -m research.cl_ho_ho2_replication {cl_ho|ho_ho2}")
    main(sys.argv[1])
