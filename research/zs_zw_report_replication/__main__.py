"""Stage one fixed experiment and call the existing NautilusTrader entry point.

No custom strategy simulation, matching, fills or backtest accounting lives here.
"""
import csv
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import shutil
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = ROOT/"data/future/backtest/zs_zw_report_replication_20261103"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def protected_hashes():
    return {str(p.relative_to(ROOT)):sha(p)
            for name in ("src", "scripts", "research", "data", "doc", "docs")
            if (ROOT/name).exists() for p in (ROOT/name).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and not p.is_relative_to(OUT)}


def main():
    import pandas as pd

    config = json.loads((HERE/"config.json").read_text())
    params = json.loads((ROOT/"src/config/backtest_params_future.json").read_text())
    params.update(config["parameter_overrides"])
    assert params["in_sample"] == 200 and params["out_of_sample"] == 50
    assert params["stop_loss_z"] == 4 and params["entry_z"] == 2
    assert config["multipliers"] == [50,50]
    baseline = ROOT/"data/future/backtest/native_gc_gc2_20261102"
    packages = sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions())
    assert packages == (baseline/"requirements-installed.txt").read_text().splitlines()
    protected = protected_hashes()
    OUT.mkdir(parents=True,exist_ok=False)
    inputs = OUT/"inputs"
    inputs.mkdir()
    details, dates = {}, None
    for symbol in config["assets"]:
        source = ROOT/"data/future/new_logic_prices"/(symbol+"_corrected.csv")
        audit = ROOT/"data/future/new_logic_prices/audit"/symbol
        mapping = pd.read_csv(audit/"contract_mapping.csv",dtype={"date":str})
        prices = pd.read_csv(source,dtype={"date":str})
        pd.testing.assert_frame_equal(prices,mapping[list(prices.columns)],check_exact=True)
        report = json.loads((audit/"validation_report.json").read_text())
        provenance = json.loads((audit/"provenance.json").read_text())
        receipt = json.loads((ROOT/"data/future/raw/databento_commodities"/symbol/"receipt.json").read_text())
        assert report["all_checks_passed"] and all(t["exact_prefix_match"] for t in report["prefix_tests"])
        for schema, record in receipt["downloads"].items():
            assert sha(ROOT/record["path"]) == record["sha256_compressed"] == provenance["source_sha256"][schema]
        assert prices.date.is_unique and pd.to_datetime(prices.date).is_monotonic_increasing
        assert (pd.to_datetime(prices.date).dt.dayofweek < 5).all()
        with source.open(newline="") as handle:
            reader = csv.DictReader(handle)
            columns,rows = reader.fieldnames,list(reader)
        history = [r for r in rows if r["date"] < config["evaluation_start"]]
        evaluation = [r for r in rows if config["evaluation_start"] <= r["date"] <= config["evaluation_end"]]
        staged = history[-199:]+evaluation
        assert len(evaluation) == 599 and len(staged) == 798
        assert staged[199]["date"] == config["evaluation_start"]
        current_dates = [r["date"] for r in staged]
        if dates is None: dates = current_dates
        assert dates == current_dates
        target = inputs/(symbol+".csv")
        with target.open("x",newline="") as handle:
            writer = csv.DictWriter(handle,fieldnames=columns)
            writer.writeheader()
            writer.writerows(staged)
        details[symbol] = dict(source_path=str(source.relative_to(ROOT)),source_sha256=sha(source),
                               staged_sha256=sha(target),source_rows=len(rows),staged_rows=len(staged),
                               warmup_rows=199,warmup_start=staged[0]["date"],warmup_end=history[-1]["date"],
                               evaluation_rows=len(evaluation),evaluation_start=evaluation[0]["date"],
                               evaluation_end=evaluation[-1]["date"],weekend_rows_excluded=0)
    planned = [dict(estimation_start=dates[i-199],estimation_end=dates[i],estimation_observations=200,
                    trading_start=dates[i],trading_end=dates[min(i+49,len(dates)-1)],
                    trading_observations=min(50,len(dates)-i)) for i in range(199,len(dates),50)]
    pd.DataFrame(planned).to_csv(OUT/"planned_walk_forward.csv",index=False)
    (OUT/"params_used.json").write_text(json.dumps(params,indent=2)+"\n")
    shutil.copyfile(HERE/"config.json",OUT/"config_used.json")
    shutil.copyfile(baseline/"requirements-installed.txt",OUT/"requirements-installed.txt")
    (OUT/"matplotlib_cache").mkdir()
    os.environ["MPLCONFIGDIR"] = str(OUT/"matplotlib_cache")
    from src.engine.data.loader import create_futures_instrument
    from nautilus_trader.model.objects import Price,Quantity
    units=[]
    for symbol in config["assets"]:
        instr=create_futures_instrument(symbol,50,size_prec=0)
        low=instr.notional_value(Quantity.from_str("1"),Price.from_str("1000.00")).as_double()
        high=instr.notional_value(Quantity.from_str("1"),Price.from_str("1000.25")).as_double()
        assert low == 50_000 and high-low == 12.5
        units.append(dict(symbol=symbol,multiplier=50,notional_at_1000_cents=low,quarter_cent_value=high-low))
    manifest = dict(backtest_runs=0,completed=False,protocol_fixed_before_run=True,
                    native_engine_only=True,custom_backtest_engine=False,data_downloaded=False,broker_connected=False,
                    input_details=details,parameters=params,protected_sha256=protected,
                    research_sha256={str(p.relative_to(ROOT)):sha(p) for p in HERE.iterdir() if p.is_file()},
                    report_sha256=sha(ROOT/"doc/Portfolio Strategy Performance Report.pdf"),unit_checks=units,
                    reused_native_entrypoint="research.gc_gc2_report_replication.single_lag.run_single_lag",
                    strategy_class="research.zs_zw_report_replication.strategy.ResearchStrategy")
    manifest_path=OUT/"manifest.json"
    manifest_path.write_text(json.dumps(manifest,indent=2)+"\n")
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(name)s %(message)s",
                        handlers=[logging.FileHandler(OUT/"run.log"),logging.StreamHandler()])
    import research.gc_gc2_report_replication.single_lag as native
    from .strategy import ResearchStrategy
    # Substitute only the instrument-agnostic native research strategy class.
    # The existing engine setup, fee model, execution and exports are reused.
    manifest.update(backtest_runs=1,run_started=True)
    manifest_path.write_text(json.dumps(manifest,indent=2)+"\n")
    with patch.object(native,"WFAStrategy",ResearchStrategy):
        result=native.run_single_lag(lag_name="ZSZW",assets=config["assets"],coint_vec=[],
                                    multipliers=config["multipliers"],params=params,prices_dir=str(inputs),
                                    output_dir=str(OUT/"native"),initial_cash=config["initial_reference_capital"],
                                    integer_qty=True,log_price=False)
    assert result and not result["equity"].empty
    (OUT/"native/signals.json").write_text(json.dumps(result["signals"],default=str,indent=2)+"\n")
    (OUT/"native/returned_metrics.json").write_text(json.dumps(result["metrics"],default=str,indent=2)+"\n")
    assert protected == protected_hashes()
    manifest.update(completed=True,original_code_data_and_prior_results_preserved=True)
    manifest_path.write_text(json.dumps(manifest,indent=2)+"\n")
    print("Exactly one native NautilusTrader run saved:",OUT)


if __name__ == "__main__":
    main()
