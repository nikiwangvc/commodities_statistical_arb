"""Build causal GC/GC2 research CSVs from saved Databento files, entirely offline.

Only data/future/new_logic_prices/ is written. Original prices, downloads,
metadata, configurations, and the project's stitcher are never modified.
Run --self-test for synthetic regression tests without writing output files.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left
import csv
from dataclasses import dataclass
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
META = ROOT / "data/future/metadata"
OUTPUT = ROOT / "data/future/new_logic_prices"
OUTPUT_FILENAMES = {"GC": "GC_corrected.csv", "GC2": "GC2_corrected.csv"}
PRICE_COLS = ["open", "high", "low", "close"]
DAY = pd.Timedelta(days=1)
VOLUME_WINDOW_DAYS = 60


def utc(value) -> pd.Timestamp:
    stamp = pd.Timestamp(value)
    return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")


def day_text(value) -> str:
    return utc(value).strftime("%Y-%m-%d")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class Contract:
    instrument_id: str
    raw_symbol: str
    expiration: pd.Timestamp
    activation: pd.Timestamp
    known_at: pd.Timestamp
    definition_csv_row: int = 0
    tick_size: float = 0.1

    @property
    def expiry_day(self):
        return self.expiration.normalize()


def load_definitions(path: Path) -> tuple[dict[str, Contract], int]:
    """Retain first knowledge timestamps; refuse changing contract metadata.

    The saved GC definitions are stable. A future source with revisions needs
    versioned as-of handling instead of silently using a later specification.
    """
    catalog, signatures = {}, {}
    total = 0
    fields = ("raw_symbol", "expiration", "activation", "exchange", "currency",
              "unit_of_measure_qty", "min_price_increment", "security_update_action")
    with gzip.open(path, "rt", newline="") as source:
        reader = csv.DictReader(source)
        for row in reader:
            total += 1
            if row["instrument_class"] != "F" or not re.fullmatch(r"GC[FGHJKMNQUVXZ]\d{1,4}", row["raw_symbol"]):
                continue
            if row["currency"] != "USD" or float(row["unit_of_measure_qty"]) != 100:
                raise ValueError("Unexpected GC currency or contract size.")
            if row["security_update_action"] != "A":
                raise ValueError("Definition changes require versioned as-of handling.")
            iid = row["instrument_id"]
            signature = tuple(row[field] for field in fields)
            if iid in signatures and signatures[iid] != signature:
                raise ValueError(f"Changing metadata for instrument {iid}; refusing a static mapping.")
            signatures[iid] = signature
            known_at = max(utc(row["ts_recv"]), utc(row["ts_event"]))
            if iid not in catalog or known_at < catalog[iid].known_at:
                catalog[iid] = Contract(
                    iid, row["raw_symbol"], utc(row["expiration"]), utc(row["activation"]),
                    known_at, reader.line_num, float(row["min_price_increment"]),
                )
    return catalog, total


def load_bars(path: Path, catalog: dict[str, Contract]) -> tuple[pd.DataFrame, int]:
    source = pd.read_csv(path, dtype={"instrument_id": str})
    count = len(source)
    source["source_csv_row"] = np.arange(2, count + 2)
    bars = source[source["instrument_id"].isin(catalog)].copy()
    bars["date"] = pd.to_datetime(bars["ts_event"], utc=True, format="ISO8601")
    if not (bars["date"] == bars["date"].dt.normalize()).all():
        raise ValueError("Expected UTC-midnight OHLCV-1d bar timestamps.")
    if not (bars["rtype"] == 35).all():
        raise ValueError("Expected OHLCV-1d records (rtype 35).")
    bars[PRICE_COLS + ["volume"]] = bars[PRICE_COLS + ["volume"]].apply(pd.to_numeric, errors="raise")
    if not np.isfinite(bars[PRICE_COLS + ["volume"]].to_numpy()).all():
        raise ValueError("Nonfinite raw observation.")
    if (bars[PRICE_COLS] <= 0).any().any() or (bars["volume"] < 0).any():
        raise ValueError("Invalid raw price or volume.")
    if not (bars["volume"] == np.floor(bars["volume"])).all():
        raise ValueError("Futures volume must be an integer.")
    bars["volume"] = bars["volume"].astype("int64")
    if bars.duplicated(["instrument_id", "date"]).any():
        raise ValueError("Duplicate contract/date raw observations.")
    if ((bars["high"] < bars[["open", "close"]].max(axis=1)) |
            (bars["low"] > bars[["open", "close"]].min(axis=1))).any():
        raise ValueError("Invalid raw OHLC ordering.")
    return bars.sort_values(["date", "instrument_id"]).reset_index(drop=True), count


def construct(catalog, bars, start, end, roll_days=5, max_anchor_age_days=7):
    """One chronological state machine; no current-day data drives selection.

    A UTC-day bar dated D becomes available at D+1 00:00 UTC. Eligibility
    requires known metadata, activation, a prior completed trade bar, and an
    expiry outside the buffer. GC never regresses to an earlier expiry. GC2 is
    the next eligible expiry after GC; newly trading intervening months can
    change GC2 independently. Both changes are recorded explicitly.
    """
    start, end = utc(start).normalize(), utc(end).normalize()
    records = bars.to_dict("records")
    lookup = {(r["instrument_id"], r["date"]): r for r in records}
    dates = {iid: [] for iid in catalog}
    for row in records:
        dates[row["instrument_id"]].append(row["date"])
    for values in dates.values():
        values.sort()
    ranked = sorted(catalog, key=lambda iid: (catalog[iid].expiration, iid))

    def had_prior_trade(iid, decision):
        return bool(dates[iid]) and dates[iid][0] < decision

    def eligible(iid, decision):
        c = catalog[iid]
        return (c.known_at <= decision and c.activation <= decision and
                c.expiry_day > decision + roll_days * DAY and had_prior_trade(iid, decision))

    def anchor(old, new, decision):
        a = dates[old][:bisect_left(dates[old], decision)]
        b = dates[new][:bisect_left(dates[new], decision)]
        common = set(a).intersection(b)
        if not common:
            return None
        at = max(common)
        if decision - at > max_anchor_age_days * DAY:
            return None
        return at, lookup[(old, at)]["close"], lookup[(new, at)]["close"]

    mapping, events, schedule, exclusions = [], [], [], []
    pair = None
    factors = [1.0, 1.0]
    source_dates = {r["date"] for r in records}
    for decision in pd.date_range(start, end, freq="D"):
        pool = [iid for iid in ranked if eligible(iid, decision)]
        reason, desired = "hold", None
        if pair is None:
            if len(pool) >= 2:
                desired = tuple(pool[:2])
                reason = "initialize_from_prior_information"
        else:
            front, back = pair
            if front not in pool:
                later = [iid for iid in pool if catalog[iid].expiration > catalog[front].expiration]
                if len(later) >= 2:
                    desired = tuple(later[:2])
                    reason = "calendar_or_eligibility"
            else:
                prior = decision - DAY
                a, b = lookup.get((front, prior)), lookup.get((back, prior))
                crossover = (prior >= catalog[front].expiry_day - VOLUME_WINDOW_DAYS * DAY and
                             back in pool and a is not None and b is not None and
                             a["volume"] > 0 and b["volume"] > a["volume"])
                chosen_front = back if crossover else front
                later = [iid for iid in pool if catalog[iid].expiration > catalog[chosen_front].expiration]
                if later:
                    desired = (chosen_front, later[0])
                    reason = "previous_utc_day_volume" if crossover else "next_eligible_back_contract"

        anchors, deferred = {}, False
        if desired is not None and desired != pair:
            if pair is not None:
                for leg in range(2):
                    if desired[leg] != pair[leg]:
                        found = anchor(pair[leg], desired[leg], decision)
                        if found is None:
                            deferred = True
                        else:
                            anchors[leg] = found
            if not deferred:
                old_pair = pair
                for leg, iid in enumerate(desired):
                    old = old_pair[leg] if old_pair else None
                    if old == iid:
                        continue
                    before = factors[leg]
                    found = anchors.get(leg)
                    if found is not None:
                        factors[leg] *= found[1] / found[2]
                    events.append({
                        "decision_time_utc": decision.isoformat(), "series": ("GC", "GC2")[leg],
                        "reason": reason, "old_instrument_id": old or "",
                        "old_raw_symbol": catalog[old].raw_symbol if old else "",
                        "new_instrument_id": iid, "new_raw_symbol": catalog[iid].raw_symbol,
                        "new_expiration": catalog[iid].expiration.isoformat(),
                        "anchor_date": day_text(found[0]) if found else "",
                        "anchor_available_at": (found[0] + DAY).isoformat() if found else "",
                        "old_anchor_close": found[1] if found else None,
                        "new_anchor_close": found[2] if found else None,
                        "factor_before": before, "factor_after": factors[leg],
                        "volume_observation_date": day_text(decision - DAY) if reason == "previous_utc_day_volume" else "",
                        "volume_front_instrument_id": old_pair[0] if reason == "previous_utc_day_volume" else "",
                        "volume_back_instrument_id": old_pair[1] if reason == "previous_utc_day_volume" else "",
                        "prior_front_volume": lookup[(old_pair[0], decision-DAY)]["volume"] if reason == "previous_utc_day_volume" else None,
                        "prior_back_volume": lookup[(old_pair[1], decision-DAY)]["volume"] if reason == "previous_utc_day_volume" else None,
                    })
                pair = desired

        status, missing = "included", []
        if pair is None:
            status = "insufficient_eligible_contracts_with_prior_history"
        elif not all(eligible(iid, decision) for iid in pair):
            status = "no_prior_overlap_for_required_roll" if deferred else "insufficient_eligible_contracts"
        else:
            missing = [("GC", "GC2")[leg] for leg, iid in enumerate(pair) if (iid, decision) not in lookup]
            if missing:
                status = "missing_selected_contract_bar"
        schedule.append({
            "date": day_text(decision), "decision_time_utc": decision.isoformat(),
            "GC_instrument_id": pair[0] if pair else "", "GC2_instrument_id": pair[1] if pair else "",
            "GC_raw_symbol": catalog[pair[0]].raw_symbol if pair else "",
            "GC2_raw_symbol": catalog[pair[1]].raw_symbol if pair else "",
            "GC_adjustment_factor": factors[0], "GC2_adjustment_factor": factors[1],
            "requested_GC": desired[0] if desired else "", "requested_GC2": desired[1] if desired else "",
            "change_deferred_missing_prior_anchor": deferred, "status": status,
        })
        if status != "included":
            if decision in source_dates:
                exclusions.append({"date": day_text(decision), "reason": status,
                                   "missing_series": ",".join(missing),
                                   "GC_raw_symbol": catalog[pair[0]].raw_symbol if pair else "",
                                   "GC2_raw_symbol": catalog[pair[1]].raw_symbol if pair else ""})
            continue
        if pair[0] == pair[1] or catalog[pair[0]].expiration >= catalog[pair[1]].expiration:
            raise AssertionError("The selected legs must have distinct, ordered expirations.")
        for leg, iid in enumerate(pair):
            raw, c = lookup[(iid, decision)], catalog[iid]
            entry = {"series": ("GC", "GC2")[leg], "date": day_text(decision),
                     "decision_time_utc": decision.isoformat(), "bar_available_at": (decision + DAY).isoformat(),
                     "instrument_id": iid, "raw_symbol": c.raw_symbol, "expiration": c.expiration.isoformat(),
                     "activation": c.activation.isoformat(), "metadata_known_at": c.known_at.isoformat(),
                     "definition_csv_row": c.definition_csv_row, "source_csv_row": raw.get("source_csv_row", 0),
                     "adjustment_factor": factors[leg], "volume": int(raw["volume"]), "tick_size": c.tick_size}
            for col in PRICE_COLS:
                entry["raw_" + col] = float(raw[col])
                entry[col] = round(float(raw[col]) * factors[leg], 6)
            mapping.append(entry)
    return {"mapping": pd.DataFrame(mapping), "events": pd.DataFrame(events),
            "schedule": pd.DataFrame(schedule), "exclusions": pd.DataFrame(exclusions, columns=[
                "date", "reason", "missing_series", "GC_raw_symbol", "GC2_raw_symbol"])}


def validate(result, catalog, bars, roll_days=5, max_anchor_age_days=7):
    """Check saved-row semantics against independent source lookups."""
    m = result["mapping"]
    if m.empty:
        raise AssertionError("No complete paired observations were constructed.")
    assert not m.duplicated(["series", "date"]).any(), "Duplicate output observations"
    a, b = (m[m.series == name].reset_index(drop=True) for name in ("GC", "GC2"))
    assert a.date.equals(b.date), "Legs do not have identical paired dates"
    assert a.date.is_monotonic_increasing, "Output dates are not ordered"
    assert (a.instrument_id != b.instrument_id).all(), "Same contract selected on both legs"
    assert (pd.to_datetime(a.expiration) < pd.to_datetime(b.expiration)).all(), "Expirations are not ordered"
    assert np.isfinite(m[PRICE_COLS + ["adjustment_factor"]].to_numpy()).all()
    assert (m[PRICE_COLS + ["adjustment_factor"]] > 0).all().all()
    assert (m.high >= m[["open", "close"]].max(axis=1)).all()
    assert (m.low <= m[["open", "close"]].min(axis=1)).all()
    source = {(r["instrument_id"], r["date"]): r for r in bars.to_dict("records")}
    first_dates = bars.groupby("instrument_id").date.min().to_dict()
    max_error = 0.0
    for row in m.to_dict("records"):
        when, iid = utc(row["date"]), row["instrument_id"]
        c, raw = catalog[iid], source[(iid, when)]
        assert c.known_at <= when and c.activation <= when, "Future metadata/activation used"
        assert c.expiry_day > when + roll_days * DAY, "Contract inside expiry buffer"
        assert first_dates[iid] < when, "No prior completed trade bar"
        assert row["volume"] == raw["volume"], "Volume was not preserved"
        for col in PRICE_COLS:
            assert row["raw_" + col] == raw[col], "Raw price mismatch"
            error = abs(row[col] - raw[col] * row["adjustment_factor"])
            max_error = max(max_error, error)
            assert error <= 0.00000051, "Adjustment arithmetic mismatch"
    events = result["events"]
    assert pd.to_datetime(events.decision_time_utc).is_monotonic_increasing
    for name in ("GC", "GC2"):
        leg = events[events.series == name]
        assert not leg.decision_time_utc.duplicated().any(), "Multiple changes per leg/decision"
        for row in leg.to_dict("records"):
            if not row["old_instrument_id"]:
                assert row["factor_after"] == 1.0
                continue
            decision, anchor_date = utc(row["decision_time_utc"]), utc(row["anchor_date"])
            if name == "GC":
                assert catalog[row["new_instrument_id"]].expiration > catalog[row["old_instrument_id"]].expiration
            assert anchor_date + DAY <= decision, "Incomplete/future adjustment anchor"
            assert decision - anchor_date <= max_anchor_age_days * DAY, "Stale anchor"
            old = source[(row["old_instrument_id"], anchor_date)]
            new = source[(row["new_instrument_id"], anchor_date)]
            assert old["close"] == row["old_anchor_close"] and new["close"] == row["new_anchor_close"]
            assert np.isclose(row["factor_after"], row["factor_before"] * old["close"] / new["close"], rtol=1e-13)
            if row["reason"] == "previous_utc_day_volume":
                observation = utc(row["volume_observation_date"])
                trigger_front = row["volume_front_instrument_id"]
                trigger_back = row["volume_back_instrument_id"]
                assert observation + DAY == decision
                assert observation >= catalog[trigger_front].expiry_day - VOLUME_WINDOW_DAYS * DAY
                assert source[(trigger_front, observation)]["volume"] == row["prior_front_volume"]
                assert source[(trigger_back, observation)]["volume"] == row["prior_back_volume"]
                assert row["prior_back_volume"] > row["prior_front_volume"] > 0
    equal_volume = int((a.volume.to_numpy() == b.volume.to_numpy()).sum())
    return {"all_checks_passed": True, "paired_observations": len(a),
            "start": a.date.iloc[0], "end": a.date.iloc[-1], "same_contract_dates": 0,
            "equal_volume_distinct_contract_dates": equal_volume, "maximum_adjustment_rounding_error": max_error,
            "contract_change_records_including_initialization": len(events),
            "excluded_source_dates": len(result["exclusions"]),
            "sunday_paired_observations": int((pd.to_datetime(a.date).dt.dayofweek == 6).sum()),
            "GC_contracts_used": int(a.instrument_id.nunique()), "GC2_contracts_used": int(b.instrument_id.nunique()),
            "prior_report_warmup_observations": int((a.date < "2023-11-20").sum()),
            "report_period_observations": int((a.date >= "2023-11-20").sum())}


def check_prefixes(result, catalog, bars, start, end, roll_days, max_anchor_age_days):
    """Rebuild with future prices AND future definitions removed."""
    checks = []
    for cutoff in ("2023-11-20", "2024-06-30", "2025-12-31"):
        stop = utc(cutoff)
        if not utc(start) < stop < utc(end):
            continue
        known = {iid: c for iid, c in catalog.items() if c.known_at <= stop + DAY}
        past = bars[(bars.date <= stop) & bars.instrument_id.isin(known)].copy()
        shorter = construct(known, past, start, stop, roll_days, max_anchor_age_days)
        expected = result["mapping"][result["mapping"].date <= cutoff].reset_index(drop=True)
        pd.testing.assert_frame_equal(expected, shorter["mapping"].reset_index(drop=True))
        checks.append({"cutoff_inclusive": cutoff, "exact_prefix_match": True, "paired_rows": len(expected) // 2})
    return checks


METHODOLOGY = """# Corrected GC/GC2 construction

These are research series built offline from the existing Databento GLBX.MDP3
GC.FUT parent download: OHLCV-1d plus definition. No original code, raw data,
metadata or original_logic_prices files are changed. No broker, SDK or network
connection is used. No backtest or trading orders are executed.

Only GC_corrected.csv and GC2_corrected.csv live at the top of new_logic_prices/.
All supporting files, including this README, live in its audit/ subdirectory.
The validation report's output_sha256 paths are relative to new_logic_prices/.

## Meaning of GC and GC2

The universe includes all listed standard 100-ounce USD GC outright months,
not only the six most liquid months. Metadata must have been received, the
contract must be activated, and at least one trade bar must have completed
before a decision. Expirations must lie MORE than five calendar days beyond
the decision date. Initial GC is the nearest eligible expiration; GC2 is the
next eligible expiration. GC is then held until the calendar/eligibility gate
or a volume crossover advances it. GC never moves back to an earlier expiry.
Newly trading intervening expiries may change GC2 independently; those changes
are explicit and are not backwards-in-time roll events. This is a defined
research convention, not a claim that it matches the sponsor's contract chain.

## Decisions and missing data

Decisions occur at 00:00 UTC on every calendar date. A bar stamped D summarizes
UTC day D and becomes available at D+1 00:00 UTC. Volume crossovers require BOTH
legs' bars from exactly the previous UTC date, front volume > 0, and back volume
greater than front volume. Missing prior volume does not trigger a crossover.
The volume observation must be within 60 calendar days before the front
contract's expiry, retaining the original stitcher's volume-search window.
Same-day price or volume NEVER selects a contract. Sunday bars are retained.

Both legs' prospective changes are considered together. Each change needs an
old/new common completed bar no more than seven calendar days old. Missing
anchors defer the change; if the existing pair is ineligible, output is excluded
until a causal change is possible. No future overlap search or filling occurs.
These are selection-effective dates, NOT claimed trade execution timestamps.
Actual fill timing and market opening times require a separate execution model.

Missing CURRENT bars do not cause a switch to a different contract. Both output
CSVs include only common observed dates, with all exclusions recorded. On dates
without any gold observations, the schedule still records the decision state.

## Price and volume conventions

GC_corrected.csv and GC2_corrected.csv contain forward-ratio-adjusted OHLC (six decimal places)
and exact unadjusted source volume. Each leg starts with factor 1. On a change:

    new_factor = old_factor * old_prior_close / new_prior_close

Both closes come from the SAME latest common completed UTC date, never a
future or current incomplete bar. Earlier output is not rewritten as new
observations arrive. Ratios maintain continuity at the prior anchor, not a
guarantee of no market move between bars. All source prices, IDs, symbols,
factors and timestamps are retained in contract_mapping.csv. raw_prices.csv
contains the unadjusted selected observations for both legs.

Adjusted prices are signal inputs. They are not exchange-executable prices or
actual settlement prices. Original-engine P&L on these synthetic levels is a
comparison experiment, not validated dated-contract P&L. Actual fills/P&L need
raw dated contracts, contract multipliers, roll transactions and costs.

## Differences from the original builder

* No import or reuse of src/brokers/ib/continuous/stitcher_ratio.py.
* Chronological state, not independently computed and potentially unordered
  expiry-pair rolls followed by backwards overlapping segments/deduplication.
* Distinct, ordered contract IDs and expiries checked on EVERY paired date.
* Metadata receipt and activation dates checked as of every decision.
* Prior completed UTC-day volume, not same-date full-day volume.
* Calendar gate tested every day, including candidates whose gate is later
  than the eventual file end; an earlier volume roll is not suppressed.
* All saved price history retained; no artificial six-month contract slices.
* Forward ratios from prior shared closes, not full-sample backward adjustment
  or adjustment using prices first available after the historical roll.
* Explicit seven-day anchor-age limit, missing-data exclusions, and auditable
  independent back-contract changes when newly active months become eligible.
* Original outputs/metadata stay intact; all corrected artifacts live here.

## Limitations

The first day has no pre-download completed history for initialization. Some
thin nearby months have missing bars. UTC-day bars differ from exchange-session
bars and IB useRTH bars. Saved definitions do not provide first-notice dates;
the five-day expiry buffer does NOT establish delivery-safe trading eligibility.
No actual first-notice rule, margin, execution, settlement, or liquidity model
is claimed. Stable contract metadata is required; revisions cause a refusal,
rather than using future contract specifications. Source feed completeness and
the sponsor's exact original inputs have not been independently established.
Next-midnight bar availability is a research assumption; provider publication
latency and subsequent source corrections are not modeled by these saved bars.
Five-day roll and seven-day anchor values are defaults; provenance.json records
the actual parameters used for this build.

## Separate experiments (not run by this builder)

A: unchanged original strategy/engine + original_logic_prices. Establish the
existing implementation baseline, acknowledging the audited input defects.
B: unchanged original strategy rules/engine + new_logic_prices. Use identical
parameters and common evaluation dates. Differences reflect construction,
selection, timing, adjustment and available-date changes documented above;
they do not isolate a single bug or validate executable P&L.
C: improved rules later, using the same corrected construction and an untouched
holdout. Compare against B before proposing any performance improvement.

Keep all experiment results separate. Do not edit original configurations.
Passing data checks establishes construction consistency and causal use of the
saved history; it does not establish profitability or reproduce reported returns.

## Reproduction

    python3 -B scripts/build_databento_gold_csv.py --self-test
    python3 -B scripts/build_databento_gold_csv.py

Dependencies: pandas and numpy (versions recorded in provenance.json). Outputs
are never overwritten. Use the explicit corrected price path for later tests;
the original strategy's input defaults have intentionally not been changed.
The original CSV reader expects GC.csv and GC2.csv for strategy symbols GC/GC2.
For experiment B, stage the corrected files under those names in a separate
experiment input directory. Audit series labels remain GC and GC2.
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--start", default="2023-01-01")
    parser.add_argument("--end-inclusive", default="2026-04-10")
    parser.add_argument("--roll-days", type=int, default=5)
    parser.add_argument("--max-anchor-age-days", type=int, default=7)
    args = parser.parse_args()
    if args.self_test:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(ConstructionTests)
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
            raise SystemExit(1)
        return
    start, end = utc(args.start).normalize(), utc(args.end_inclusive).normalize()
    if start > end or args.roll_days < 0 or args.max_anchor_age_days < 1:
        parser.error("Use ordered dates, a nonnegative expiry buffer, and a positive anchor age.")
    if OUTPUT.is_symlink() or (OUTPUT.exists() and any(OUTPUT.iterdir())):
        raise FileExistsError("Corrected output directory must be empty; no files will be overwritten.")
    receipt_path = META / "databento_gc_download_receipt.json"
    receipt = json.loads(receipt_path.read_text())
    request = receipt["request"]
    if request["dataset"] != "GLBX.MDP3" or request["symbols"] != "GC.FUT" or request["stype_in"] != "parent":
        raise ValueError("Unexpected raw download request.")
    if start < utc(request["start"]) or end + DAY > utc(request["end"]):
        raise ValueError("Requested dates exceed saved source coverage.")
    protected = {str(receipt_path.relative_to(ROOT)): sha256(receipt_path)}
    inputs = {}
    for schema in ("definition", "ohlcv-1d"):
        record = receipt["downloads"][schema]
        path = ROOT / record["path"]
        digest = sha256(path)
        if digest != record["sha256_compressed"]:
            raise ValueError("Raw download checksum differs from receipt.")
        protected[record["path"]] = digest
        inputs[schema] = path
    for name in ("GC.csv", "GC2.csv"):
        path = ROOT / "data/future/original_logic_prices" / name
        protected[str(path.relative_to(ROOT))] = sha256(path)
    stitcher = ROOT / "src/brokers/ib/continuous/stitcher_ratio.py"
    protected[str(stitcher.relative_to(ROOT))] = sha256(stitcher)
    catalog, definition_count = load_definitions(inputs["definition"])
    bars, source_count = load_bars(inputs["ohlcv-1d"], catalog)
    bars = bars[bars.date <= end].copy()
    result = construct(catalog, bars, start, end, args.roll_days, args.max_anchor_age_days)
    report = validate(result, catalog, bars, args.roll_days, args.max_anchor_age_days)
    report["prefix_invariance_tests"] = check_prefixes(
        result, catalog, bars, start, end, args.roll_days, args.max_anchor_age_days)
    report["raw_definition_records"] = definition_count
    report["raw_price_records_before_outright_filter"] = source_count
    report["known_outright_instrument_ids"] = len(catalog)
    for relative, digest in protected.items():
        if sha256(ROOT / relative) != digest:
            raise AssertionError("A protected input changed during construction.")
    report["protected_input_checksums_unchanged"] = True
    m = result["mapping"]
    files = {}
    for name in ("GC", "GC2"):
        files[OUTPUT_FILENAMES[name]] = m[m.series == name][["date", *PRICE_COLS, "volume"]].to_csv(
            index=False, float_format="%.6f")
    files["contract_mapping.csv"] = m.to_csv(index=False)
    files["raw_prices.csv"] = m[["series", "date", "instrument_id", "raw_symbol", "expiration",
                                 *["raw_" + c for c in PRICE_COLS], "volume", "source_csv_row"]].to_csv(index=False)
    files["roll_events.csv"] = result["events"].to_csv(index=False)
    files["contract_schedule.csv"] = result["schedule"].to_csv(index=False)
    files["excluded_dates.csv"] = result["exclusions"].to_csv(index=False)
    files["adjustment_factors.csv"] = m[["series", "date", "instrument_id", "adjustment_factor"]].to_csv(index=False)
    files["README.md"] = METHODOLOGY
    files = {name if name in OUTPUT_FILENAMES.values() else "audit/" + name: content
             for name, content in files.items()}
    report["output_sha256"] = {name: hashlib.sha256(content.encode()).hexdigest() for name, content in files.items()}
    files["audit/validation_report.json"] = json.dumps(report, indent=2) + "\n"
    provenance = {"method_version": "causal-gold-v1", "source_request": request,
                  "output_files": OUTPUT_FILENAMES,
                  "audit_directory": "audit",
                  "requested_start": day_text(start), "requested_end_inclusive": day_text(end),
                  "roll_days": args.roll_days, "max_anchor_age_days": args.max_anchor_age_days,
                  "volume_window_days_before_expiry": VOLUME_WINDOW_DAYS,
                  "protected_input_sha256": protected, "builder_sha256": sha256(Path(__file__)),
                  "python_version": sys.version, "pandas_version": pd.__version__, "numpy_version": np.__version__,
                  "market_data_downloaded": False, "broker_connected": False, "backtest_run": False}
    files["audit/provenance.json"] = json.dumps(provenance, indent=2) + "\n"
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (OUTPUT / name).parent.mkdir(parents=True, exist_ok=True)
        with (OUTPUT / name).open("x", newline="") as output:
            output.write(content)
    print(json.dumps(report, indent=2))


class ConstructionTests(unittest.TestCase):
    """Regression tests for selection, missingness, timing, and future leakage."""

    def fixture(self):
        known = utc("2022-12-01")
        catalog = {str(i): Contract(str(i), symbol, utc(expiry), known, known) for i, symbol, expiry in (
            (1, "GCG3", "2023-02-24"), (2, "GCH3", "2023-03-29"), (3, "GCJ3", "2023-04-26"))}
        rows = []
        for offset, date in enumerate(pd.date_range("2023-01-01", "2023-01-05", tz="UTC")):
            for i in range(1, 4):
                close = 100 * i + offset
                volume = 100 if i == 1 else (10 if offset == 0 else 200) if i == 2 else 5
                rows.append({"instrument_id": str(i), "date": date, "open": close, "high": close + 1,
                             "low": close - 1, "close": close, "volume": volume, "source_csv_row": len(rows) + 2})
        return catalog, pd.DataFrame(rows)

    def build(self, catalog=None, bars=None, end="2023-01-05"):
        if catalog is None:
            catalog, bars = self.fixture()
        return construct(catalog, bars, "2023-01-01", end)

    def test_distinct_contracts_and_source_reconciliation(self):
        catalog, bars = self.fixture()
        report = validate(self.build(catalog, bars), catalog, bars)
        self.assertEqual(report["same_contract_dates"], 0)
        self.assertTrue(report["all_checks_passed"])

    def test_volume_roll_waits_for_completed_day(self):
        result = self.build()["mapping"]
        gc = result[result.series == "GC"].set_index("date")
        self.assertEqual(gc.loc["2023-01-02", "instrument_id"], "1")
        self.assertEqual(gc.loc["2023-01-03", "instrument_id"], "2")

    def test_missing_current_bar_excludes_pair_without_substitution(self):
        catalog, bars = self.fixture()
        bars = bars[~((bars.instrument_id == "2") & (bars.date == utc("2023-01-03")))]
        result = self.build(catalog, bars)
        self.assertNotIn("2023-01-03", result["mapping"].date.tolist())
        self.assertIn("missing_selected_contract_bar", result["exclusions"].reason.tolist())
        day = result["schedule"].set_index("date").loc["2023-01-03"]
        self.assertEqual(day.GC_instrument_id, "2")

    def test_volume_trigger_retains_original_60_day_window(self):
        catalog, bars = self.fixture()
        catalog = {iid: Contract(c.instrument_id, c.raw_symbol, c.expiration + 100 * DAY,
                                 c.activation, c.known_at) for iid, c in catalog.items()}
        gc = self.build(catalog, bars)["mapping"]
        self.assertTrue((gc.loc[gc.series == "GC", "instrument_id"] == "1").all())

    def test_future_prices_do_not_rewrite_history(self):
        catalog, bars = self.fixture()
        full = self.build(catalog, bars)["mapping"]
        cutoff = utc("2023-01-03")
        shorter = self.build(catalog, bars[bars.date <= cutoff], "2023-01-03")["mapping"]
        pd.testing.assert_frame_equal(full[full.date <= "2023-01-03"].reset_index(drop=True), shorter)
        changed = bars.copy()
        changed.loc[changed.date > cutoff, PRICE_COLS] *= 9
        later = self.build(catalog, changed)["mapping"]
        pd.testing.assert_frame_equal(full[full.date <= "2023-01-03"].reset_index(drop=True),
                                      later[later.date <= "2023-01-03"].reset_index(drop=True))

    def test_newly_trading_intervening_expiry_changes_back_only(self):
        catalog, bars = self.fixture()
        c2, c3 = catalog["2"], catalog["3"]
        catalog["2"] = Contract("2", c2.raw_symbol, c3.expiration, c2.activation, c2.known_at)
        catalog["3"] = Contract("3", c3.raw_symbol, c2.expiration, c3.activation, c3.known_at)
        bars = bars[~((bars.instrument_id == "3") & (bars.date < utc("2023-01-03")))].copy()
        bars.loc[:, "volume"] = 10
        result = self.build(catalog, bars)
        validate(result, catalog, bars)
        schedule = result["schedule"].set_index("date")
        self.assertEqual(schedule.loc["2023-01-03", "GC2_instrument_id"], "2")
        self.assertEqual(schedule.loc["2023-01-04", "GC2_instrument_id"], "3")
        self.assertEqual(schedule.loc["2023-01-04", "GC_instrument_id"], "1")

    def test_future_metadata_is_not_eligible(self):
        catalog, bars = self.fixture()
        c = catalog["3"]
        catalog["3"] = Contract(c.instrument_id, c.raw_symbol, c.expiration, c.activation, utc("2023-01-04"))
        m = self.build(catalog, bars)["mapping"]
        self.assertFalse(((m.instrument_id == "3") & (m.date < "2023-01-04")).any())

    def test_activation_midday_waits_for_next_decision(self):
        catalog, bars = self.fixture()
        c = catalog["3"]
        catalog["3"] = Contract(c.instrument_id, c.raw_symbol, c.expiration, utc("2023-01-03T12:00Z"), c.known_at)
        m = self.build(catalog, bars)["mapping"]
        self.assertFalse(((m.instrument_id == "3") & (m.date <= "2023-01-03")).any())

    def test_adjustments_use_prior_shared_close(self):
        result = self.build()
        gc = result["events"][(result["events"].series == "GC") & (result["events"].old_instrument_id != "")].iloc[0]
        self.assertEqual(gc.anchor_date, "2023-01-02")
        self.assertAlmostEqual(gc.factor_after, 101 / 201)
        old = result["mapping"][(result["mapping"].series == "GC") & (result["mapping"].date == "2023-01-02")].iloc[0]
        self.assertEqual(old.adjustment_factor, 1.0)

    def test_no_prior_overlap_does_not_use_current_or_future_price(self):
        catalog, bars = self.fixture()
        c = catalog["1"]
        catalog["1"] = Contract(c.instrument_id, c.raw_symbol, utc("2023-01-10"), c.activation, c.known_at)
        # Initial A/B have Jan 1 bars; B/C do not overlap until Jan 5.
        bars = bars[~(((bars.instrument_id == "2") & (bars.date == utc("2023-01-02"))) |
                      ((bars.instrument_id == "3") & bars.date.isin([
                          utc("2023-01-01"), utc("2023-01-03"), utc("2023-01-04")])))]
        bars = bars.copy()
        bars.loc[:, "volume"] = 10
        result = self.build(catalog, bars)
        excluded = result["exclusions"].set_index("date")
        self.assertEqual(excluded.loc["2023-01-05", "reason"], "no_prior_overlap_for_required_roll")

    def test_no_initialization_from_current_day(self):
        result = self.build()
        self.assertNotIn("2023-01-01", result["mapping"].date.tolist())

    def test_invalid_volume_is_detected(self):
        catalog, bars = self.fixture()
        result = self.build(catalog, bars)
        result["mapping"].loc[0, "volume"] += 1
        with self.assertRaisesRegex(AssertionError, "Volume"):
            validate(result, catalog, bars)


if __name__ == "__main__":
    main()
