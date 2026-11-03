"""Invoke the timing research copy of the original NautilusTrader single-pair engine."""
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]
A = ROOT/"data/future/backtest/native_gc_gc2_20261102"
OUT = ROOT/"data/future/backtest/gc_gc2_timing_ab_20261102"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    OUT.mkdir(parents=True, exist_ok=False)
    baseline_hashes = {str(p.relative_to(A)):sha(p) for p in A.rglob("*") if p.is_file()}
    original = json.loads((A/"manifest.json").read_text())
    for name, expected in original["original_sha256"].items():
        assert sha(ROOT/name) == expected, name
    packages = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions())
    assert packages == (A/"requirements-installed.txt").read_text().splitlines()
    inputs = OUT/"inputs"
    inputs.mkdir()
    for symbol in ("GC", "GC2"):
        source = ROOT/"data/future/new_logic_prices"/f"{symbol}_corrected.csv"
        assert sha(source) == original["input_sha256"][str(source.relative_to(ROOT))]
        shutil.copyfile(source, inputs/f"{symbol}.csv")
        assert sha(source) == sha(A/"inputs"/f"{symbol}.csv")
    shutil.copyfile(A/"params_used.json", OUT/"params_used.json")
    shutil.copyfile(A/"lags_used.json", OUT/"lags_used.json")
    shutil.copyfile(A/"requirements-installed.txt", OUT/"requirements-installed.txt")
    os.environ["MPLCONFIGDIR"] = str(OUT/"matplotlib_cache")
    (OUT/"matplotlib_cache").mkdir()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        handlers=[logging.FileHandler(OUT/"B.log"), logging.StreamHandler()])
    from .single_lag import run_single_lag
    lag = original["lag"]
    manifest = dict(experiments=["A: saved original native engine", "B: synchronization/completion/execution timing only"],
                    baseline_path=str(A), baseline_sha256=baseline_hashes,
                    original_sha256=original["original_sha256"], input_sha256=original["input_sha256"],
                    parameters=original["parameters"], lag=lag, initial_cash=1_000_000,
                    source_evaluation_start="2023-01-04", source_evaluation_end="2026-04-10",
                    research_sha256={str(p.relative_to(ROOT)):sha(p) for p in Path(__file__).parent.glob("*.py")},
                    native_engine_only=True)
    (OUT/"manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    result = run_single_lag(lag_name="Lag2", assets=lag["Assets"], coint_vec=lag["Coint_Vector"],
                            multipliers=lag["multiple"], params=original["parameters"],
                            prices_dir=str(inputs), output_dir=str(OUT/"B"), initial_cash=1_000_000,
                            integer_qty=True, log_price=False)
    assert result and not result["equity"].empty
    (OUT/"B/signals.json").write_text(json.dumps(result["signals"], default=str, indent=2)+"\n")
    (OUT/"B/returned_metrics.json").write_text(json.dumps(result["metrics"], default=str, indent=2)+"\n")
    assert baseline_hashes == {str(p.relative_to(A)):sha(p) for p in A.rglob("*") if p.is_file()}
    for name, expected in original["original_sha256"].items():
        assert sha(ROOT/name) == expected, name
    manifest["B_completed"] = True
    manifest["A_and_original_code_preserved"] = True
    (OUT/"manifest.json").write_text(json.dumps(manifest, indent=2)+"\n")
    print("NautilusTrader experiment B completed; A reused unchanged. Results:", OUT)


if __name__ == "__main__":
    main()
