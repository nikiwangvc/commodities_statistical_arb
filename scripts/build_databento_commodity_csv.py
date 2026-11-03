"""Offline corrected commodity construction, retaining raw inputs for comparison.

Creates new files only. No original configuration/code or existing CSV is edited.
Run --self-test without loading market data or creating output files.
"""
from __future__ import annotations

import argparse
from bisect import bisect_left
import csv
import datetime as dt
import gzip
import importlib.util
import json
import logging
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest

import numpy as np
import pandas as pd

from build_databento_gold_csv import Contract, DAY, PRICE_COLS, day_text, load_bars, sha256, utc
from download_databento_commodities import DATASETS, base_request, saved_receipt

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/future/raw/databento_commodities"
OUTPUT = ROOT / "data/future/new_logic_prices"
ORIGINAL = ROOT / "data/future/original_logic_prices"
START, END = utc("2023-01-01"), utc("2026-04-10")
ROLL_DAYS, VOLUME_WINDOW, ANCHOR_AGE = 5, 60, 7
PRICE_UNITS = {
    "KE": {"native_price_unit": "US cents per bushel", "contract_quantity": 5000,
           "native_tick_size": 0.25, "usd_tick_value": 12.5, "usd_point_value": 50.0,
           "source": "https://www.cmegroup.com/education/brochures-and-handbooks/wheat-futures-and-options"},
    "ZM": {"native_price_unit": "US dollars per short ton", "contract_quantity": 100,
           "native_tick_size": 0.1, "usd_tick_value": 10.0, "usd_point_value": 100.0,
           "source": "https://www.cmegroup.com/markets/agriculture/oilseeds/soybean-meal/specs"},
    "ZS": {"native_price_unit": "US cents per bushel", "contract_quantity": 5000,
           "native_tick_size": 0.25, "usd_tick_value": 12.5, "usd_point_value": 50.0,
           "source": "https://www.cmegroup.com/markets/agriculture/oilseeds/soybean/specs"},
    "ZW": {"native_price_unit": "US cents per bushel", "contract_quantity": 5000,
           "native_tick_size": 0.25, "usd_tick_value": 12.5, "usd_point_value": 50.0,
           "source": "https://www.cmegroup.com/education/brochures-and-handbooks/wheat-futures-and-options"},
    "SF": {"native_price_unit": "US cents per pound", "contract_quantity": 112000,
           "native_tick_size": 0.01, "usd_tick_value": 11.20, "usd_point_value": 1120.0,
           "source": "https://www.ice.com/products/914/Sugar-No-16-Futures"},
}
DELIVERY_MONTHS = {"KE": [3,5,7,9,12], "ZM": [1,3,5,7,8,9,10,12], "SF": [1,3,5,7,9,11],
                   "ZS": [1,3,5,7,8,9,11], "ZW": [3,5,7,9,12]}


def contract_month(symbol, raw_symbol, expiration):
    """Parse monthly outrights only; ICE maturity can differ from expiry month.

    ICE format: https://databento.com/docs/datasets/ifus-impact#symbology
    """
    if DATASETS[symbol].startswith("IF"):
        match = re.fullmatch(re.escape(symbol) + r"\s+FM([FGHJKMNQUVXZ])00(\d{2})!", raw_symbol)
        if not match:
            return None
        year = 2000 + int(match[2])
    else:
        match = re.fullmatch(re.escape(symbol) + r"([FGHJKMNQUVXZ])(\d{1,4})", raw_symbol)
        if not match:
            return None
        year = utc(expiration).year
        if not str(year).endswith(match[2]):
            raise ValueError("Contract symbol year disagrees with its expiration.")
    month = "FGHJKMNQUVXZ".index(match[1]) + 1
    if symbol in {"ZS", "ZW"} and month not in DELIVERY_MONTHS[symbol]:
        return None
    return year, month


def definitions(path, symbol):
    catalog, signatures, details = {}, {}, {}
    count = 0
    fields = ("raw_symbol", "expiration", "activation", "exchange", "currency", "unit_of_measure",
              "unit_of_measure_qty", "min_price_increment", "display_factor", "security_update_action")
    with gzip.open(path, "rt", newline="") as source:
        reader = csv.DictReader(source)
        for row in reader:
            count += 1
            if row["instrument_class"] != "F":
                continue
            maturity = contract_month(symbol, row["raw_symbol"], row["expiration"])
            if maturity is None:
                continue
            expected_currency = "USX" if symbol == "SF" else "USD"
            if row["currency"] != expected_currency or row["security_update_action"] != "A":
                raise ValueError("Currency or changing metadata needs separate as-of handling.")
            if symbol == "SF" and (row["exchange"] != "IFUS" or row["unit_of_measure"] != "lb"
                                   or float(row["unit_of_measure_qty"]) != 112000):
                raise ValueError("Unexpected SF exchange, unit or contract size.")
            if symbol in {"ZS", "ZW"} and (row["exchange"] != "XCBT" or row["unit_of_measure"] != "BU"
                                           or float(row["unit_of_measure_qty"]) != 5000):
                raise ValueError("Unexpected CBOT grain exchange, unit or contract size.")
            iid = row["instrument_id"]
            signature = tuple(row[f] for f in fields)
            if iid in signatures and signatures[iid] != signature:
                raise ValueError(f"Changing definition for {symbol} {iid}; refusing static mapping.")
            signatures[iid] = signature
            known = max(utc(row["ts_recv"]), utc(row["ts_event"]))
            # ICE does not populate activation in these snapshots. Start eligibility
            # at our first observed definition, never at an inferred earlier listing.
            # construct_front additionally requires a prior completed priced bar.
            if row["activation"]:
                activation, activation_basis = utc(row["activation"]), "source_activation"
            elif symbol == "SF":
                activation, activation_basis = known, "first_observed_definition_and_prior_priced_bar"
            else:
                raise ValueError("Missing source activation requires a product-specific policy.")
            if iid not in catalog or known < catalog[iid].known_at:
                catalog[iid] = Contract(iid, row["raw_symbol"], utc(row["expiration"]), activation,
                                        known, reader.line_num, float(row["min_price_increment"]))
                details[iid] = {f: row[f] for f in fields}
                details[iid].update(instrument_id=iid, metadata_known_at=known.isoformat(), definition_csv_row=reader.line_num)
                details[iid].update(contract_year=maturity[0], contract_month=maturity[1])
                details[iid].update(eligibility_not_before=activation.isoformat(), activation_basis=activation_basis)
    if not catalog:
        raise ValueError("No dated outright contracts matched the requested root.")
    return catalog, details, count


def load_commodity_bars(path, catalog, symbol):
    """Keep ICE on-exchange priced bars; audit every excluded source record.

    IFUS publishes separate XOFF bars and may emit volume without priced OHLC.
    https://databento.com/docs/datasets/ifus-impact#system-priced-legs
    Publisher IDs: https://github.com/databento/dbn/blob/main/rust/dbn/src/publishers.rs
    """
    if symbol != "SF":
        bars, count = load_bars(path, catalog)
        return bars, count, pd.DataFrame()
    source = pd.read_csv(path, dtype={"instrument_id": str})
    count = len(source)
    source["source_csv_row"] = np.arange(2, count+2)
    source["date"] = pd.to_datetime(source.ts_event, utc=True, format="ISO8601")
    if not (source.date == source.date.dt.normalize()).all() or not (source.rtype == 35).all():
        raise ValueError("Expected UTC-midnight OHLCV-1d observations.")
    if not source.publisher_id.isin([97, 98]).all():
        raise ValueError("Unexpected IFUS publisher; review before constructing prices.")
    source[PRICE_COLS+["volume"]] = source[PRICE_COLS+["volume"]].apply(pd.to_numeric, errors="raise")
    source["reason"] = ""
    source.loc[~source.instrument_id.isin(catalog), "reason"] = "not_dated_outright"
    source.loc[source.instrument_id.isin(catalog) & (source.publisher_id == 98), "reason"] = "off_exchange_publisher"
    on_exchange = (source.reason == "")
    # Undefined prices cannot supply OHLC or a ratio anchor. Never fill them.
    source.loc[on_exchange & source[PRICE_COLS].isna().any(axis=1), "reason"] = "undefined_ohlc"
    rejected = source[source.reason != ""].copy()
    bars = source[source.reason == ""].drop(columns="reason").copy()
    if not np.isfinite(bars[PRICE_COLS+["volume"]].to_numpy()).all():
        raise ValueError("Nonfinite on-exchange price or volume.")
    if (bars[PRICE_COLS] <= 0).any().any() or (bars.volume < 0).any() or not (bars.volume == np.floor(bars.volume)).all():
        raise ValueError("Invalid on-exchange price or volume.")
    if bars.duplicated(["instrument_id", "date"]).any():
        raise ValueError("Duplicate on-exchange contract/date observations.")
    if ((bars.high < bars[["open", "close"]].max(axis=1)) |
            (bars.low > bars[["open", "close"]].min(axis=1))).any():
        raise ValueError("Invalid on-exchange OHLC ordering.")
    bars["volume"] = bars.volume.astype("int64")
    return bars.sort_values(["date", "instrument_id"]).reset_index(drop=True), count, rejected


def validate_snapshot_catalog(symbol, catalog, details):
    required = {(year, month) for year in range(2023, 2027) for month in DELIVERY_MONTHS[symbol]}
    if symbol == "SF":
        # January 2023 sugar stopped trading in December 2022, before our period.
        required.remove((2023, 1))
    observed = {(d["contract_year"], d["contract_month"]) for d in details.values()}
    if not required <= observed:
        raise ValueError("Snapshot catalog is missing standard delivery months; obtain targeted definitions before building.")
    for c in catalog.values():
        if 2023 <= c.expiration.year <= 2026 and c.known_at > max(START+2*DAY, c.expiry_day-180*DAY):
            raise ValueError("Snapshot metadata arrived too late for an unambiguous roll selection.")


def construct_front(catalog, bars, start=START, end=END):
    """Select one front series using only prior completed UTC bars.

    The next contract is a volume reference, not a second required output leg.
    A missing current back-contract bar must not discard a valid front bar.
    """
    lookup = {(r["instrument_id"], r["date"]): r for r in bars.to_dict("records")}
    dates = {iid: sorted(day for key, day in lookup if key == iid) for iid in catalog}
    ranked = sorted(catalog, key=lambda iid: (catalog[iid].expiration, iid))

    def eligible(iid, at):
        c = catalog[iid]
        return (c.known_at <= at and c.activation <= at and c.expiry_day > at + ROLL_DAYS * DAY
                and bool(dates[iid]) and dates[iid][0] < at)

    def prior_anchor(old, new, at):
        common = set(dates[old][:bisect_left(dates[old], at)]) & set(dates[new][:bisect_left(dates[new], at)])
        if not common or at - max(common) > ANCHOR_AGE * DAY:
            return None
        day = max(common)
        return day, lookup[(old, day)]["close"], lookup[(new, day)]["close"]

    front, factor = None, 1.0
    mapping, events, schedule, excluded = [], [], [], []
    source_dates = {date for _, date in lookup}
    for at in pd.date_range(utc(start), utc(end), freq="D"):
        pool = [iid for iid in ranked if eligible(iid, at)]
        desired, reason, reference = None, "hold", None
        if front is None:
            if pool:
                desired, reason = pool[0], "initialize_from_prior_information"
        else:
            later = [iid for iid in pool if catalog[iid].expiration > catalog[front].expiration]
            reference = later[0] if later else None
            if front not in pool:
                desired, reason = reference, "calendar_or_eligibility"
            else:
                prior = at - DAY
                a, b = lookup.get((front, prior)), lookup.get((reference, prior))
                if (reference and prior >= catalog[front].expiry_day - VOLUME_WINDOW * DAY and
                        a is not None and b is not None and b["volume"] > a["volume"] > 0):
                    desired, reason = reference, "previous_utc_day_volume"
        anchor, deferred = None, False
        if desired is not None and desired != front:
            if front is not None:
                anchor = prior_anchor(front, desired, at)
                deferred = anchor is None
            if not deferred:
                old, before = front, factor
                if anchor:
                    factor *= anchor[1] / anchor[2]
                events.append({"decision_time_utc": at.isoformat(), "reason": reason,
                               "old_instrument_id": old or "", "new_instrument_id": desired,
                               "old_raw_symbol": catalog[old].raw_symbol if old else "",
                               "new_raw_symbol": catalog[desired].raw_symbol,
                               "anchor_date": day_text(anchor[0]) if anchor else "",
                               "anchor_available_at": (anchor[0]+DAY).isoformat() if anchor else "",
                               "old_anchor_close": anchor[1] if anchor else None,
                               "new_anchor_close": anchor[2] if anchor else None,
                               "factor_before": before, "factor_after": factor,
                               "volume_observation_date": day_text(at-DAY) if reason == "previous_utc_day_volume" else "",
                               "prior_front_volume": lookup[(old, at-DAY)]["volume"] if reason == "previous_utc_day_volume" else None,
                               "prior_back_volume": lookup[(desired, at-DAY)]["volume"] if reason == "previous_utc_day_volume" else None})
                front = desired
        status = "included"
        if front is None:
            status = "no_eligible_contract_with_prior_history"
        elif not eligible(front, at):
            status = "no_prior_overlap_for_required_roll" if deferred else "no_eligible_contract"
        elif (front, at) not in lookup:
            status = "missing_selected_front_bar"
        schedule.append({"date": day_text(at), "decision_time_utc": at.isoformat(),
                         "instrument_id": front or "", "raw_symbol": catalog[front].raw_symbol if front else "",
                         "volume_reference_id": reference or "", "requested_contract_id": desired or "",
                         "change_deferred": deferred, "factor": factor, "status": status})
        if status != "included":
            if at in source_dates:
                excluded.append({"date": day_text(at), "reason": status})
            continue
        c, raw = catalog[front], lookup[(front, at)]
        row = {"date": day_text(at), "decision_time_utc": at.isoformat(), "bar_available_at": (at+DAY).isoformat(),
               "instrument_id": front, "raw_symbol": c.raw_symbol, "expiration": c.expiration.isoformat(),
               "activation": c.activation.isoformat(), "metadata_known_at": c.known_at.isoformat(),
               "definition_csv_row": c.definition_csv_row, "source_csv_row": raw.get("source_csv_row", 0),
               "adjustment_factor": factor, "volume": int(raw["volume"]), "tick_size": c.tick_size}
        for col in PRICE_COLS:
            row["raw_"+col] = float(raw[col])
            row[col] = round(float(raw[col])*factor, 6)
        mapping.append(row)
    return {"mapping": pd.DataFrame(mapping), "events": pd.DataFrame(events),
            "schedule": pd.DataFrame(schedule), "excluded": pd.DataFrame(excluded, columns=["date", "reason"])}


def validate_front(result, catalog, bars):
    m, events = result["mapping"], result["events"]
    assert not m.empty and not m.date.duplicated().any() and m.date.is_monotonic_increasing
    assert np.isfinite(m[PRICE_COLS+["adjustment_factor"]].to_numpy()).all()
    assert (m[PRICE_COLS+["adjustment_factor"]] > 0).all().all()
    assert (m.high >= m[["open", "close"]].max(axis=1)).all()
    assert (m.low <= m[["open", "close"]].min(axis=1)).all()
    source = {(r["instrument_id"], r["date"]): r for r in bars.to_dict("records")}
    first = bars.groupby("instrument_id").date.min().to_dict()
    for row in m.to_dict("records"):
        at, iid = utc(row["date"]), row["instrument_id"]
        c, raw = catalog[iid], source[(iid, at)]
        assert c.known_at <= at and c.activation <= at and first[iid] < at
        assert c.expiry_day > at + ROLL_DAYS*DAY
        assert row["volume"] == raw["volume"]
        for col in PRICE_COLS:
            assert row["raw_"+col] == raw[col]
            assert abs(row[col]-raw[col]*row["adjustment_factor"]) <= 0.00000051
    assert pd.to_datetime(events.decision_time_utc).is_monotonic_increasing
    assert not events.decision_time_utc.duplicated().any()
    for event in events.to_dict("records"):
        if not event["old_instrument_id"]:
            assert event["factor_after"] == 1
            continue
        old, new = event["old_instrument_id"], event["new_instrument_id"]
        at, anchor = utc(event["decision_time_utc"]), utc(event["anchor_date"])
        assert catalog[new].expiration > catalog[old].expiration
        assert anchor+DAY <= at and at-anchor <= ANCHOR_AGE*DAY
        assert source[(old, anchor)]["close"] == event["old_anchor_close"]
        assert source[(new, anchor)]["close"] == event["new_anchor_close"]
        assert np.isclose(event["factor_after"], event["factor_before"]*event["old_anchor_close"]/event["new_anchor_close"], rtol=1e-13)
        if event["reason"] == "previous_utc_day_volume":
            prior = utc(event["volume_observation_date"])
            assert prior+DAY == at and prior >= catalog[old].expiry_day-VOLUME_WINDOW*DAY
            assert source[(new, prior)]["volume"] > source[(old, prior)]["volume"] > 0
    return {"all_checks_passed": True, "rows": len(m), "start": m.date.iloc[0], "end": m.date.iloc[-1],
            "source_contracts": int(m.instrument_id.nunique()), "changes_including_initialization": len(events),
            "excluded_source_dates": len(result["excluded"])}


def original_baseline(catalog, bars):
    """Execute ONLY the original pure stitcher; no IB package imports or file edits."""
    source = ROOT / "src/brokers/ib/continuous/stitcher_ratio.py"
    spec = importlib.util.spec_from_file_location("retained_original_commodity_stitcher", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.logger = logging.getLogger("retained_original_commodity_stitcher_silent")
    module.logger.addHandler(logging.NullHandler())
    module.logger.propagate = False
    class FrozenClock(dt.datetime):
        @classmethod
        def utcnow(cls):
            return dt.datetime.combine(END.date(), dt.time(23, 59, 59))
    module.datetime = FrozenClock
    vault, chain_rows, ids = {}, [], {}
    frame = bars.copy()
    frame["date"] = frame.date.dt.tz_localize(None)
    for iid in sorted(catalog, key=lambda key: catalog[key].expiration):
        c = catalog[iid]
        expiry = c.expiry_day.tz_localize(None)
        if expiry < START.tz_localize(None)-90*DAY or expiry > END.tz_localize(None)+180*DAY:
            continue
        key = expiry.strftime("%Y%m%d")
        if key in ids:
            raise ValueError("Two contracts share an expiry; original vault cannot represent them.")
        ids[key] = iid
        contract = SimpleNamespace(lastTradeDateOrContractMonth=key, localSymbol=c.raw_symbol)
        chain_rows.append({"expiry": expiry.to_pydatetime(), "contract": contract})
        stop = min(expiry+5*DAY, END.tz_localize(None))
        selected = frame[(frame.instrument_id == iid) & (frame.date >= stop-pd.DateOffset(months=6)) & (frame.date <= stop)]
        vault[key] = selected[["date", *PRICE_COLS, "volume"]].copy()
    chain = pd.DataFrame(chain_rows).sort_values("expiry").reset_index(drop=True)
    rolls = module._build_roll_schedule(vault, chain, 4, 5)
    front, _, events = module.stitch_ratio(vault, chain, years=4, roll_days=5, method="ratio", return_events=True)
    front = front[(front.date >= START.tz_localize(None)) & (front.date <= END.tz_localize(None))].copy()
    segments = []
    def get(c):
        return vault.get(c.lastTradeDateOrContractMonth, pd.DataFrame())
    def add(c, mask, factor):
        source_frame = get(c)
        if source_frame.empty:
            return
        part = source_frame.loc[mask(source_frame), ["date", *PRICE_COLS, "volume"]].copy()
        for col in PRICE_COLS:
            part.rename(columns={col:"raw_"+col}, inplace=True)
        part["instrument_id"] = ids[c.lastTradeDateOrContractMonth]
        part["raw_symbol"] = c.localSymbol
        part["adjustment_factor"] = factor
        segments.append(part)
    last, _, _, last_back, _ = rolls[-1]
    add(last_back, lambda f: f.date >= last, 1.)
    factor = 1.
    for at, _, old, new, _ in reversed(rolls):
        a, b = module._latest_close(get(old), at), module._latest_close(get(new), at)
        if a is not None and b is not None:
            factor *= b/a
            add(old, lambda f, at=at: f.date < at, factor)
    mapping = pd.concat(segments, ignore_index=True).drop_duplicates("date", keep="first")
    mapping = front.merge(mapping, on="date", suffixes=("", "_source"), validate="one_to_one")
    assert (mapping.volume == mapping.volume_source).all()
    for col in PRICE_COLS:
        assert np.allclose(mapping[col], mapping["raw_"+col]*mapping.adjustment_factor, rtol=0, atol=0.00000051)
    front["date"] = front.date.dt.strftime("%Y-%m-%d")
    mapping["date"] = mapping.date.dt.strftime("%Y-%m-%d")
    return front, mapping, pd.DataFrame(events), {
        "rows": len(front), "original_stitcher_sha256": sha256(source),
        "non_increasing_roll_schedule_steps": sum(rolls[i][0] <= rolls[i-1][0] for i in range(1,len(rolls))),
        "warning": "Intentional original-logic baseline with known defects; not validated as causal or executable.",
    }


NOTES = """# Commodity source preservation and method comparison

Raw Databento downloads (contract definitions and OHLCV-1d requests)
are kept, unchanged, in data/future/raw/databento_commodities/{symbol}/, together
with requests, quoted costs and compressed-file checksums in receipt.json.
Price requests include all dated contracts and listed spreads. Definitions are
requested for dated outright symbols or a product parent. Each receipt identifies
the source actually used: full saved definition history or small January
snapshots. Snapshot inputs additionally require all standard 2023-2026 delivery
months and metadata available before its contract could affect a roll. Observed
metadata must be stable across the supplied records. Intermediate revisions
are not independently audited when only snapshots are supplied. Only dated
outright contracts are used. No data is bought during construction.
Only completed inputs with matching receipts/checksums are used. Partial failed
downloads are preserved separately and never used for construction.

Corrected: data/future/new_logic_prices/{symbol}_corrected.csv.
Original-logic CSVs are not generated during this corrected-data build.
The original code, original configurations, and all existing gold CSVs are intact.

Corrected prices use the chronological/as-of methodology developed for gold:
known and activated metadata, prior completed trade history, five-calendar-day
expiry buffer, prior-day volume triggers within 60 days before expiry, and a
forward ratio using the latest old/new common completed bar within seven days.
Dates are UTC days. Same-day data cannot select a contract. Research assumes
day D bars become available at D+1 midnight; publication delays/corrections are
not modeled. Missing current front bars are excluded without filling/substitution.
The reference next-month bar is not required on the current day for a front-only
series. Each commodity has its own contract chain. ICE outright names are parsed
separately from CME names. Delivery month is not assumed equal to expiration month.
When ICE supplies no activation timestamp, the eligibility lower bound is the
first observed definition, together with a prior completed priced bar. The raw
activation remains blank in contract_catalog.csv; this is not a verified listing date.
For SF, USX prices are cents per pound. Only publisher 97 (IFUS.IMPACT.IFUS)
supplies prices and volume; publisher 98 (IFUS.IMPACT.XOFF) is excluded. Bars
with undefined OHLC cannot supply an output or ratio anchor and are excluded
from volume comparisons too. Every discarded source row is recorded in
excluded_source_records.csv. See https://databento.com/docs/datasets/ifus-impact.
Sparse trading or missing roll anchors can leave a partial series. Passing
reconciliation/prefix tests does not establish complete daily coverage. Inspect
coverage and warnings in validation_report.json before using this input.

Source price units are retained exactly. contract_catalog.csv retains currency,
display factor, tick size and unit-of-measure quantities from the definitions.
No additional display-factor conversion or multiplier is applied to price data.
Source volumes are unchanged. The original strategy's multipliers still require
separate P&L validation against these price units before financial conclusions.
First-notice dates are unavailable here; the expiry buffer does not establish
delivery-safe trading eligibility. These are research series, not execution prices.

Prefix tests remove future prices and definitions and require unchanged earlier
corrected rows. Corrected prices and volumes reconcile to their raw sources.
The preserved raw downloads allow a later original-logic comparison without
buying the data again; that comparison is not part of this build.

Experiment A: original strategy + original-logic CSVs.
Experiment B: original strategy rules + corrected CSVs, common evaluation dates.
Experiment C: improved strategy later, evaluated separately against B.
No strategy/backtest/broker or order API is run by this script. Later experiment B
should stage corrected filenames under their original symbols in a separate run-input
directory to retain original configuration symbols. Keep all results separate.

Reproduce tests: python3 -B scripts/build_databento_commodity_csv.py --self-test
Build missing: python3 -B scripts/build_databento_commodity_csv.py --symbols KE SF --reuse-existing
Existing outputs are never overwritten. pandas/numpy versions and script hashes
are recorded in provenance.json. Audits for each root live in their own directory.
"""


def reuse_output(symbol):
    """Reuse only a CSV reconciled to its audit and unchanged raw-source hashes."""
    receipt = saved_receipt(symbol)
    audit = OUTPUT/"audit"/symbol
    report = json.loads((audit/"validation_report.json").read_text())
    provenance = json.loads((audit/"provenance.json").read_text())
    if not report["all_checks_passed"] or not all(t["exact_prefix_match"] for t in report["prefix_tests"]):
        raise ValueError("Existing output does not have passing validation.")
    if provenance["request"] != base_request(symbol):
        raise ValueError("Existing output uses different source dates/dataset.")
    for schema in ("definition", "ohlcv-1d"):
        if provenance["source_sha256"][schema] != receipt["downloads"][schema]["sha256_compressed"]:
            raise ValueError("Existing output provenance differs from its raw receipt.")
    mapping = pd.read_csv(audit/"contract_mapping.csv", dtype={"date":str, "instrument_id":str})
    prices = pd.read_csv(OUTPUT/(symbol+"_corrected.csv"), dtype={"date":str})
    pd.testing.assert_frame_equal(prices, mapping[["date", *PRICE_COLS, "volume"]], check_exact=True)
    if len(prices) != report["rows"]:
        raise ValueError("Existing output row count differs from its validation report.")
    return mapping, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", choices=sorted(PRICE_UNITS), default=["KE", "ZM"])
    parser.add_argument("--reuse-existing", action="store_true", help="Verify and reuse completed outputs without rewriting them")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(FrontTests)
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
            raise SystemExit(1)
        return
    symbols = sorted(set(args.symbols))
    pair_path = OUTPUT / "audit" / ("_".join(symbols)+"_validation.json")
    if pair_path.exists() and not args.reuse_existing:
        raise FileExistsError("Existing batch audit; nothing will be overwritten.")
    for symbol in symbols:
        for path in (OUTPUT/(symbol+"_corrected.csv"), OUTPUT/"audit"/symbol):
            if path.is_symlink() or (path.exists() and not args.reuse_existing):
                raise FileExistsError(f"Existing output {path}; no files will be overwritten.")
    pending, summaries, corrected_maps, protected = {}, {}, {}, {}
    universe = {row["symbol"]:row for row in json.loads((ROOT/"src/config/universe_future.json").read_text())}
    for symbol in symbols:
        if (OUTPUT/(symbol+"_corrected.csv")).exists() or (OUTPUT/"audit"/symbol).exists():
            corrected_maps[symbol], summaries[symbol] = reuse_output(symbol)
            continue
        receipt_path = RAW/symbol/"receipt.json"
        receipt = saved_receipt(symbol)
        protected[str(receipt_path.relative_to(ROOT))] = sha256(receipt_path)
        paths = {}
        for schema in ("definition", "ohlcv-1d"):
            record = receipt["downloads"][schema]
            path = ROOT/record["path"]
            if sha256(path) != record["sha256_compressed"]:
                raise ValueError("Raw download checksum mismatch.")
            paths[schema] = path
            protected[record["path"]] = record["sha256_compressed"]
        catalog, details, count = definitions(paths["definition"], symbol)
        if "source_snapshots" in receipt["downloads"]["definition"] or symbol in {"ZS", "ZW"}:
            validate_snapshot_catalog(symbol, catalog, details)
        bars, price_count, rejected = load_commodity_bars(paths["ohlcv-1d"], catalog, symbol)
        units = {**PRICE_UNITS[symbol], "configured_multiplier":universe[symbol]["multiplier"],
                 "price_conversion_applied":False}
        tick = units["native_tick_size"]
        if any(not np.isclose(c.tick_size, tick, rtol=0, atol=1e-9) for c in catalog.values()):
            raise ValueError("Source definition tick differs from the expected product price unit; review before building.")
        ticks = bars[PRICE_COLS].to_numpy()/tick
        if not np.allclose(ticks,np.round(ticks),rtol=0,atol=1e-6):
            raise ValueError("Observed price units/ticks differ from the expected native contract convention.")
        units["configured_multiplier_matches_native_usd_point_value"] = units["configured_multiplier"] == units["usd_point_value"]
        result = construct_front(catalog, bars)
        report = validate_front(result, catalog, bars)
        report["price_units"] = units
        report["warnings"] = [] if units["configured_multiplier_matches_native_usd_point_value"] else [
            "Original multiplier does not match USD value per native price point. Original configuration is preserved; separate P&L validation is required."]
        missing = result["excluded"][result["excluded"].reason != "no_eligible_contract_with_prior_history"]
        report["coverage"] = {
            "requested_start":day_text(START), "requested_end":day_text(END),
            "usable_source_dates":int(bars.date.nunique()),
            "last_usable_source_date":day_text(bars.date.max()),
            "source_dates_excluded_by_reason":result["excluded"].reason.value_counts().to_dict(),
            "source_records_excluded_by_reason":rejected.reason.value_counts().to_dict() if not rejected.empty else {},
            "daily_coverage_requires_review":not missing.empty,
            "calendar_completeness_verified":False,
        }
        if symbol in {"ZS", "ZW"}:
            source_dates = set(bars.date.dt.strftime("%Y-%m-%d"))
            output_dates = set(result["mapping"].date)
            weekdays = set(pd.date_range(START, END, freq="B").strftime("%Y-%m-%d"))
            report["coverage"].update(
                source_trading_dates_excluded=sorted(source_dates-output_dates),
                observed_weekday_gaps_in_source=sorted(weekdays-source_dates),
                weekday_gap_note="Includes holidays/nontrading dates; not classified as missing data without an exchange calendar.",
                no_prices_filled=True,
                full_definition_history=True,
            )
        if not missing.empty:
            report["warnings"].append("Partial trade-based series: missing selected-contract bars or recent roll anchors. Not a complete daily backtest input; no missing prices were filled.")
        if symbol == "SF":
            report["warnings"].append("ICE activation is unavailable: eligibility uses the first observed definition plus prior priced history. Annual snapshots do not independently audit intermediate definition revisions.")
        report["prefix_tests"] = []
        for cutoff in ("2023-11-20", "2024-06-30", "2025-12-31"):
            stop = utc(cutoff)
            past_catalog = {iid:c for iid,c in catalog.items() if c.known_at <= stop+DAY}
            past_bars = bars[(bars.date <= stop) & bars.instrument_id.isin(past_catalog)].copy()
            short = construct_front(past_catalog, past_bars, START, stop)
            expected = result["mapping"][result["mapping"].date <= cutoff].reset_index(drop=True)
            pd.testing.assert_frame_equal(expected, short["mapping"].reset_index(drop=True))
            report["prefix_tests"].append({"cutoff":cutoff, "exact_prefix_match":True})
        corrected_maps[symbol] = result["mapping"]
        report.update(definition_records_read=count, raw_parent_price_records=price_count,
                      original_baseline_run=False)
        summaries[symbol] = report
        audit = OUTPUT/"audit"/symbol
        pending[OUTPUT/(symbol+"_corrected.csv")] = result["mapping"][["date",*PRICE_COLS,"volume"]].to_csv(index=False,float_format="%.6f")
        for name,frame in {"contract_mapping":result["mapping"],"roll_events":result["events"],
                           "contract_schedule":result["schedule"],"excluded_dates":result["excluded"],
                           "contract_catalog":pd.DataFrame(details.values())}.items():
            pending[audit/(name+".csv")] = frame.to_csv(index=False)
        if not rejected.empty:
            pending[audit/"excluded_source_records.csv"] = rejected.to_csv(index=False)
        pending[audit/"validation_report.json"] = json.dumps(report,indent=2)+"\n"
        pending[audit/"README.md"] = NOTES.replace("{symbol}",symbol)
        pending[audit/"price_units.json"] = json.dumps(units,indent=2)+"\n"
        pending[audit/"provenance.json"] = json.dumps({"root":symbol,"request":receipt["request"],
            "source_sha256":{schema:receipt["downloads"][schema]["sha256_compressed"] for schema in paths},
            "builder_sha256":sha256(Path(__file__)),"shared_gold_helpers_sha256":sha256(ROOT/"scripts/build_databento_gold_csv.py"),
            "original_baseline_run":False,
            "roll_days":ROLL_DAYS,"volume_window_days":VOLUME_WINDOW,"max_anchor_age_days":ANCHOR_AGE,
            "ice_on_exchange_only":symbol == "SF",
            "missing_activation_policy":"first_observed_definition_and_prior_priced_bar" if symbol == "SF" else "reject",
            "pandas_version":pd.__version__,"numpy_version":np.__version__,"backtest_run":False,
            "quoted_source_cost_usd":sum(r["quoted_cost_usd"] for r in receipt["downloads"].values())},indent=2)+"\n"
    common = set.intersection(*(set(m.date) for m in corrected_maps.values()))
    if not common:
        raise ValueError("Selected commodities have no common observed dates; no corrected outputs written.")
    batch = {"symbols":symbols,"common_corrected_dates":len(common),"start":min(common),"end":max(common),
             "summaries":summaries,"raw_data_retained":True,"original_baseline_run":False,"backtest_run":False}
    if pair_path.exists():
        previous = json.loads(pair_path.read_text())
        for field in ("symbols", "common_corrected_dates", "start", "end"):
            if previous[field] != batch[field]:
                raise ValueError("Existing pair audit no longer matches; nothing overwritten.")
    else:
        pending[pair_path] = json.dumps(batch,indent=2)+"\n"
    for relative,digest in protected.items():
        assert sha256(ROOT/relative) == digest
    for path,content in pending.items():
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("x",newline="") as destination:
            destination.write(content)
    print(json.dumps(batch,indent=2))


class FrontTests(unittest.TestCase):
    def test_zs_zw_contract_months_and_quote_units(self):
        self.assertEqual(contract_month("ZS", "ZSX5", "2025-11-14"), (2025, 11))
        self.assertEqual(contract_month("ZW", "ZWH5", "2025-03-14"), (2025, 3))
        for symbol, invalid in (("ZS", "ZSZ5"), ("ZW", "ZWQ5")):
            self.assertIsNone(contract_month(symbol, invalid, "2025-12-14"))
            self.assertIsNone(contract_month(symbol, "ZSX5-ZSH6", "2025-11-14"))
            self.assertEqual(PRICE_UNITS[symbol]["usd_point_value"], 50)
            self.assertEqual(PRICE_UNITS[symbol]["usd_tick_value"], 12.5)
            self.assertEqual(PRICE_UNITS[symbol]["native_tick_size"], 0.25)

    def test_zs_zw_definition_contract_size_and_asof_validation(self):
        row = dict(ts_recv="2023-01-01", ts_event="2023-01-01", instrument_class="F",
                   raw_symbol="ZSX5", expiration="2025-11-14", activation="2022-01-01",
                   exchange="XCBT", currency="USD", unit_of_measure="BU", unit_of_measure_qty="5000",
                   min_price_increment="0.25", display_factor="1", security_update_action="A", instrument_id="1")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"grain_definitions.csv.gz"
            def save(record):
                with gzip.open(path, "wt", newline="") as out:
                    writer=csv.DictWriter(out,fieldnames=list(record));writer.writeheader();writer.writerow(record)
            for symbol, name, expiry in (("ZS", "ZSX5", "2025-11-14"), ("ZW", "ZWH5", "2025-03-14")):
                record=dict(row, raw_symbol=name, expiration=expiry)
                save(record)
                catalog, _, _ = definitions(path, symbol)
                self.assertEqual(catalog["1"].known_at, utc("2023-01-01"))
                for invalid in (dict(record, unit_of_measure_qty="1000"), dict(record, exchange="XNYM"),
                                dict(record, unit_of_measure="lb"), dict(record, activation="")):
                    save(invalid)
                    with self.assertRaises(ValueError): definitions(path, symbol)

    def test_ice_metadata_uses_observed_time_when_activation_is_absent(self):
        row = dict(instrument_id="1", raw_symbol="SF  FMH0025!", instrument_class="F",
                   expiration="2025-02-10", activation="", exchange="IFUS", currency="USX",
                   unit_of_measure="lb", unit_of_measure_qty="112000", min_price_increment="0.01",
                   display_factor="", security_update_action="A", ts_recv="2024-01-01", ts_event="2024-01-01")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"definitions.csv.gz"
            def save(rows):
                with gzip.open(path, "wt", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=list(row)); writer.writeheader(); writer.writerows(rows)
            save([row, dict(row, ts_recv="2025-01-01", ts_event="2025-01-01")])
            catalog, details, _ = definitions(path, "SF")
            self.assertEqual(catalog["1"].activation, utc("2024-01-01"))
            self.assertEqual(details["1"]["activation"], "")
            self.assertEqual(details["1"]["contract_month"], 3)
            # No invented earlier activation or unintended dollar/cents conversion.
            save([dict(row, currency="USD")])
            with self.assertRaises(ValueError): definitions(path, "SF")
            save([row, dict(row, expiration="2025-02-11")])
            with self.assertRaises(ValueError): definitions(path, "SF")

    def test_ice_exclusions_preserve_on_exchange_volume_and_source_rows(self):
        row = dict(ts_event="2023-01-04T00:00:00Z", rtype=35, publisher_id=97,
                   instrument_id="1", open=36.1, high=36.1, low=36.1, close=36.1, volume=3)
        rows = [dict(row, publisher_id=98, volume=21), row,
                dict(row, ts_event="2023-01-05T00:00:00Z", open="", high="", low="", close="", volume=100),
                dict(row, instrument_id="spread")]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"bars.csv.gz"
            pd.DataFrame(rows).to_csv(path, index=False)
            before = sha256(path)
            bars, count, rejected = load_commodity_bars(path, {"1":None}, "SF")
            self.assertEqual(count, 4)
            self.assertEqual(len(bars), 1)
            self.assertEqual(bars.iloc[0].volume, 3)
            self.assertEqual(bars.iloc[0].source_csv_row, 3)
            self.assertEqual(set(rejected.reason), {"off_exchange_publisher", "undefined_ohlc", "not_dated_outright"})
            self.assertEqual(sha256(path), before)
            for invalid in ([row, row], [dict(row, open=0)], [dict(row, publisher_id=999)]):
                pd.DataFrame(invalid).to_csv(path, index=False)
                with self.assertRaises(ValueError): load_commodity_bars(path, {"1":None}, "SF")

    def test_ice_delivery_month_is_not_expiration_month(self):
        self.assertEqual(contract_month("SF", "SF   FMH0025!", "2025-02-10"), (2025, 3))
        self.assertEqual(contract_month("SF", "SF FMF0026!", "2025-12-08"), (2026, 1))
        self.assertEqual(contract_month("KE", "KEH5", "2025-03-14"), (2025, 3))

    def test_ice_options_spreads_and_wrong_products_are_rejected(self):
        for raw in ("SF FMH0025_OMPA0000011002091525", "SF 10 30951651", "SB FMH0025!", "SFH5"):
            self.assertIsNone(contract_month("SF", raw, "2025-02-10"))

    def test_missing_snapshot_contract_is_rejected(self):
        details = {str(i): {"contract_year":y, "contract_month":m}
                   for i,(y,m) in enumerate((y,m) for y in range(2023,2027) for m in DELIVERY_MONTHS["SF"])}
        validate_snapshot_catalog("SF", {}, details)
        details.pop(next(k for k,v in details.items() if (v["contract_year"],v["contract_month"]) == (2024,3)))
        with self.assertRaises(ValueError):
            validate_snapshot_catalog("SF", {}, details)

    def fixture(self):
        known = utc("2022-12-01")
        catalog = {str(i):Contract(str(i),"TEST"+str(i),utc(expiry),known,known) for i,expiry in (
            (1,"2023-02-24"),(2,"2023-03-29"),(3,"2023-04-26"))}
        rows=[]
        for n,at in enumerate(pd.date_range("2023-01-01","2023-01-05",tz="UTC")):
            for i in (1,2,3):
                close=100*i+n
                volume=100 if i==1 else (10 if n==0 else 200) if i==2 else 1
                rows.append({"instrument_id":str(i),"date":at,"open":close,"high":close+1,
                             "low":close-1,"close":close,"volume":volume})
        return catalog,pd.DataFrame(rows)

    def build(self,catalog,bars,end="2023-01-05"):
        return construct_front(catalog,bars,"2023-01-01",end)

    def test_delayed_volume_roll(self):
        c,b=self.fixture(); r=self.build(c,b)
        m=r["mapping"].set_index("date")
        self.assertEqual(m.loc["2023-01-02","instrument_id"],"1")
        self.assertEqual(m.loc["2023-01-03","instrument_id"],"2")
        validate_front(r,c,b)

    def test_missing_back_bar_does_not_remove_front(self):
        c,b=self.fixture(); b=b[~((b.instrument_id=="3") & (b.date==utc("2023-01-03")))]
        m=self.build(c,b)["mapping"].set_index("date")
        self.assertEqual(m.loc["2023-01-03","instrument_id"],"2")

    def test_missing_current_front_is_not_substituted(self):
        c,b=self.fixture(); b=b[~((b.instrument_id=="2") & (b.date==utc("2023-01-03")))]
        r=self.build(c,b)
        self.assertNotIn("2023-01-03",r["mapping"].date.tolist())
        self.assertIn("missing_selected_front_bar",r["excluded"].reason.tolist())

    def test_prefix_invariance(self):
        c,b=self.fixture(); full=self.build(c,b)["mapping"]
        short=self.build(c,b[b.date<=utc("2023-01-03")],"2023-01-03")["mapping"]
        pd.testing.assert_frame_equal(full[full.date<="2023-01-03"].reset_index(drop=True),short)

    def test_no_future_metadata(self):
        c,b=self.fixture(); old=c["1"]
        c["1"]=Contract("1",old.raw_symbol,old.expiration,old.activation,utc("2023-01-04"))
        m=self.build(c,b)["mapping"]
        self.assertFalse((m.instrument_id=="1").any())

    def test_preserves_sixty_day_volume_window(self):
        c,b=self.fixture()
        c={iid:Contract(iid,v.raw_symbol,v.expiration+100*DAY,v.activation,v.known_at) for iid,v in c.items()}
        self.assertTrue((self.build(c,b)["mapping"].instrument_id=="1").all())

    def test_forward_factor_does_not_rewrite_old_rows(self):
        c,b=self.fixture(); r=self.build(c,b)
        e=r["events"].iloc[1]
        self.assertEqual(e.anchor_date,"2023-01-02")
        self.assertAlmostEqual(e.factor_after,101/201)
        self.assertEqual(r["mapping"].iloc[0].adjustment_factor,1.)

    def test_invalid_volume_is_detected(self):
        c,b=self.fixture(); r=self.build(c,b)
        r["mapping"].loc[0,"volume"]+=1
        with self.assertRaises(AssertionError): validate_front(r,c,b)

    def test_original_baseline_reconciles_without_editing_original_code(self):
        c,b=self.fixture()
        source=ROOT/"src/brokers/ib/continuous/stitcher_ratio.py"
        before=sha256(source)
        prices,mapping,events,report=original_baseline(c,b)
        self.assertEqual(len(prices),len(mapping))
        self.assertGreater(len(events),0)
        self.assertEqual(sha256(source),before)


if __name__ == "__main__":
    main()
