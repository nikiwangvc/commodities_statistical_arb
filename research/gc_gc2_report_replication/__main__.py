"""Prepare fixed research inputs and invoke the original NautilusTrader engine once."""
import csv
import datetime as dt
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = ROOT/"data/future/backtest/gc_gc2_report_replication_20261102"
ORIGINAL_RUN = ROOT/"data/future/backtest/native_gc_gc2_20261102"
PROTECTED = [ORIGINAL_RUN, ROOT/"data/future/backtest/gc_gc2_timing_ab_20261102",
             ROOT/"research/gc_gc2_timing_fix"]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def protected_hashes():
    return {str(p.relative_to(ROOT)):sha(p) for folder in PROTECTED for p in folder.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts}


def main():
    import pandas as pd

    params = json.loads((HERE/"params.json").read_text())
    protocol = json.loads((HERE/"protocol.json").read_text())
    baseline = json.loads((ORIGINAL_RUN/"manifest.json").read_text())
    for name, expected in baseline["original_sha256"].items():
        assert sha(ROOT/name) == expected, name
    changed = {k:(baseline["parameters"][k],v) for k,v in params.items() if v != baseline["parameters"][k]}
    assert changed == {"johansen_filter":(False,True), "risk_pct":(0.03,0.05)}
    packages = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions())
    assert packages == (ORIGINAL_RUN/"requirements-installed.txt").read_text().splitlines()
    protected = protected_hashes()
    OUT.mkdir(parents=True, exist_ok=False)
    inputs = OUT/"inputs"
    inputs.mkdir()
    staged_dates = None
    input_details = {}
    for symbol in ("GC", "GC2"):
        source = ROOT/"data/future/new_logic_prices"/f"{symbol}_corrected.csv"
        assert sha(source) == baseline["input_sha256"][str(source.relative_to(ROOT))]
        with source.open(newline="") as fh:
            reader = csv.DictReader(fh)
            columns, rows = reader.fieldnames, list(reader)
        weekdays = [r for r in rows if dt.date.fromisoformat(r["date"]).weekday() < 5]
        history = [r for r in weekdays if r["date"] < protocol["evaluation_start"]]
        evaluation = [r for r in weekdays if protocol["evaluation_start"] <= r["date"] <= protocol["evaluation_end"]]
        staged = history[-(params["in_sample"]-1):]+evaluation
        assert len(staged) == 819 and len(evaluation) == 620
        assert staged[199]["date"] == protocol["evaluation_start"]
        dates = [r["date"] for r in staged]
        if staged_dates is None:
            staged_dates = dates
        assert staged_dates == dates
        target = inputs/f"{symbol}.csv"
        with target.open("w",newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=columns)
            writer.writeheader()
            writer.writerows(staged)  # Preserve every retained source field as a string.
        input_details[symbol] = dict(source_path=str(source.relative_to(ROOT)), source_sha256=sha(source),
                                    staged_sha256=sha(target), source_rows=len(rows), staged_rows=len(staged),
                                    warmup_rows=199, warmup_start=staged[0]["date"], warmup_end=history[-1]["date"],
                                    evaluation_rows=len(evaluation), evaluation_start=evaluation[0]["date"],
                                    evaluation_end=evaluation[-1]["date"],
                                    sunday_rows_excluded_in_evaluation=sum(
                                        protocol["evaluation_start"] <= r["date"] <= protocol["evaluation_end"]
                                        and dt.date.fromisoformat(r["date"]).weekday() == 6 for r in rows))
    planned = []
    for first in range(199,len(staged_dates),50):
        planned.append(dict(estimation_start=staged_dates[first-199], estimation_end=staged_dates[first],
                            estimation_observations=200, trading_start=staged_dates[first],
                            trading_end=staged_dates[min(first+49,len(staged_dates)-1)],
                            trading_observations=min(50,len(staged_dates)-first)))
    pd.DataFrame(planned).to_csv(OUT/"planned_walk_forward.csv",index=False)
    shutil.copyfile(HERE/"params.json",OUT/"params_used.json")
    shutil.copyfile(HERE/"protocol.json",OUT/"protocol_used.json")
    shutil.copyfile(ORIGINAL_RUN/"requirements-installed.txt",OUT/"requirements-installed.txt")
    (OUT/"matplotlib_cache").mkdir()
    os.environ["MPLCONFIGDIR"] = str(OUT/"matplotlib_cache")
    manifest = dict(backtest_runs=0, protocol_fixed_before_run=True, input_details=input_details,
                    parameters=params, parameter_changes=changed, initial_cash=10_000_000,
                    original_sha256=baseline["original_sha256"], protected_sha256=protected,
                    research_sha256={str(p.relative_to(ROOT)):sha(p) for p in HERE.iterdir() if p.is_file()},
                    reported_reference=dict(total_return=0.182, trades=3, win_rate=1.0, max_drawdown_rounded=0.0, sharpe=1.13),
                    report_sha256=sha(ROOT/"doc/Portfolio Strategy Performance Report.pdf"),
                    native_engine_only=True, data_downloaded=False, broker_connected=False)
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        handlers=[logging.FileHandler(OUT/"run.log"),logging.StreamHandler()])
    from .single_lag import run_single_lag
    lag = baseline["lag"]
    result = run_single_lag(lag_name="Lag2",assets=lag["Assets"],coint_vec=lag["Coint_Vector"],
                            multipliers=lag["multiple"],params=params,prices_dir=str(inputs),
                            output_dir=str(OUT/"native"),initial_cash=10_000_000,
                            integer_qty=True,log_price=False)
    assert result and not result["equity"].empty
    (OUT/"native/signals.json").write_text(json.dumps(result["signals"],default=str,indent=2)+"\n")
    (OUT/"native/returned_metrics.json").write_text(json.dumps(result["metrics"],default=str,indent=2)+"\n")
    assert protected == protected_hashes()
    for name, expected in baseline["original_sha256"].items():
        assert sha(ROOT/name) == expected, name
    manifest.update(backtest_runs=1, completed=True, original_code_and_prior_work_preserved=True)
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print("One report-matching NautilusTrader run completed:",OUT)


if __name__ == "__main__":
    main()
