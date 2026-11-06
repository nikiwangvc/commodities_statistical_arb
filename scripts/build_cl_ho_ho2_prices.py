"""Build causal CL, HO and HO2 research price series from saved Databento files (offline).

Self-contained: needs only pandas/numpy and the four raw Databento files in
data/future/raw/databento_pdf14/{CL,HO}/ (checksums pinned below).

Contract selection and adjustment (one chronological state machine, no current-day data):
  * A daily bar stamped UTC day D becomes usable at D+1 00:00 UTC.
  * A contract is eligible on decision day t if its definition was already received,
    it is activated, it has at least one completed trade bar before t, and its expiry
    is MORE than 5 calendar days after t.
  * Front = nearest eligible expiry, held until it leaves the eligible set or a
    volume crossover (previous UTC day: back volume > front volume > 0, inside the
    60 days before front expiry) advances it. Front never moves to an earlier expiry.
    Back = next eligible expiry after the front (always a different contract).
  * Forward ratio adjustment: on a change, factor *= old_close / new_close using the
    latest common completed close <= 7 days old (never a future or current bar).
    Earlier output is never rewritten. Missing anchors defer the change.
  * Output rows = dates on which both legs have a bar; every exclusion is recorded.
The rules follow the causal Databento construction used elsewhere in the project for
gold (front/second-month), re-implemented here with NYMEX contract parsing (CL/HO
contracts expire in the month BEFORE delivery, e.g. CLF4 expires Dec 2023).

Outputs (new files only, refuses to overwrite):
  data/future/prices_cl_ho_ho2/CL.csv, HO.csv, HO2.csv     date,open,high,low,close,volume
  data/future/prices_cl_ho_ho2/audit/{CL,HO}/              mapping, rolls, schedule, exclusions,
                                                          catalog, validation report, provenance

    python3 -B scripts/build_cl_ho_ho2_prices.py
"""
from __future__ import annotations

from bisect import bisect_left
import csv
from dataclasses import dataclass
import gzip
import hashlib
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/future/raw/databento_pdf14"
OUTPUT = ROOT / "data/future/prices_cl_ho_ho2"
START, END = "2023-01-01", "2026-04-10"
ROLL_DAYS, ANCHOR_AGE, VOLUME_WINDOW_DAYS = 5, 7, 60
PRICE_COLS = ["open", "high", "low", "close"]
DAY = pd.Timedelta(days=1)
MONTHS = "FGHJKMNQUVXZ"
# Raw Databento files (GLBX.MDP3, parent CL.FUT / HO.FUT, 2023-01-01..2026-04-10)
SOURCES = {
    "CL": {"definition": ("CL/definition_5b5eb7555305d81f.csv.gz",
                          "a8547fde1eb68f51f8b2032564568013e59bd9e80260dd1236b7ff04a6cd27ee"),
           "ohlcv-1d": ("CL/ohlcv-1d_a5504ada4a399f28.csv.gz",
                        "b8abc1c5e8ce163e668d2c5980f629281b47ab173ceacb90d73d3d78908262bb")},
    "HO": {"definition": ("HO/definition_d6b161c529bd2054.csv.gz",
                          "6fe449dc4da9aa06037b8cefb1772a9201855e64e6361d40a3d8b73a998ce15b"),
           "ohlcv-1d": ("HO/ohlcv-1d_17050ff459a39204.csv.gz",
                        "e10808254e62c1686ecbb41b0ba92f79a3b9711887447924a89b7d64013b1c3c")},
}
SPEC = {   # NYMEX specs: https://www.cmegroup.com/markets/energy.html
    "CL": {"exchange": "XNYM", "unit_qty": 1000.0, "native_price_unit": "US dollars per barrel",
           "usd_point_value": 1000.0, "outputs": {"front": "CL"}},
    "HO": {"exchange": "XNYM", "unit_qty": 42000.0, "native_price_unit": "US dollars per gallon",
           "usd_point_value": 42000.0, "outputs": {"front": "HO", "back": "HO2"}},
}


def utc(value):
    stamp = pd.Timestamp(value)
    return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")


def day_text(value):
    return utc(value).strftime("%Y-%m-%d")


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


@dataclass(frozen=True)
class Contract:
    instrument_id: str
    raw_symbol: str
    expiration: pd.Timestamp
    activation: pd.Timestamp
    known_at: pd.Timestamp
    definition_csv_row: int = 0
    tick_size: float = 0.01

    @property
    def expiry_day(self):
        return self.expiration.normalize()


# ───────────────────────────── inputs ─────────────────────────────
def contract_year(digits, month, expiration):
    """Resolve the 1-2 digit symbol year: delivery month at/after expiry month, within ~3 months."""
    exp = utc(expiration)
    for year in (exp.year - 1, exp.year, exp.year + 1):
        if str(year).endswith(digits):
            delivery = pd.Timestamp(year=year, month=month, day=1, tz="UTC")
            if pd.Timedelta(0) <= delivery - exp.normalize().replace(day=1) <= pd.Timedelta(days=100):
                return year
    raise ValueError(f"Cannot reconcile contract year {digits}/{month} with expiry {expiration}")


def load_definitions(path, root):
    spec, pattern = SPEC[root], re.compile(re.escape(root) + r"([FGHJKMNQUVXZ])(\d{1,2})")
    catalog, details, signatures, count = {}, {}, {}, 0
    fields = ("raw_symbol", "expiration", "activation", "exchange", "currency", "unit_of_measure",
              "unit_of_measure_qty", "min_price_increment", "security_update_action")
    with gzip.open(path, "rt", newline="") as source:
        reader = csv.DictReader(source)
        for row in reader:
            count += 1
            match = pattern.fullmatch(row["raw_symbol"]) if row["instrument_class"] == "F" else None
            if not match:
                continue
            if (row["currency"] != "USD" or row["exchange"] != spec["exchange"] or not row["activation"]
                    or float(row["unit_of_measure_qty"]) != spec["unit_qty"] or row["security_update_action"] != "A"):
                raise ValueError(f"Unexpected {root} contract metadata: {row['raw_symbol']}")
            month = MONTHS.index(match[1]) + 1
            year = contract_year(match[2], month, row["expiration"])
            iid = row["instrument_id"]
            signature = tuple(row[f] for f in fields)
            if iid in signatures and signatures[iid] != signature:
                raise ValueError(f"Changing definition for {root} {iid}; refusing static mapping.")
            signatures[iid] = signature
            known = max(utc(row["ts_recv"]), utc(row["ts_event"]))
            if iid not in catalog or known < catalog[iid].known_at:      # first knowledge time only
                catalog[iid] = Contract(iid, row["raw_symbol"], utc(row["expiration"]), utc(row["activation"]),
                                        known, reader.line_num, float(row["min_price_increment"]))
                details[iid] = {**{f: row[f] for f in fields}, "instrument_id": iid, "contract_year": year,
                                "contract_month": month, "metadata_known_at": known.isoformat(),
                                "definition_csv_row": reader.line_num}
    if not catalog:
        raise ValueError(f"No dated {root} outrights found.")
    return catalog, details, count


def load_bars(path, catalog):
    source = pd.read_csv(path, dtype={"instrument_id": str})
    count = len(source)
    source["source_csv_row"] = np.arange(2, count + 2)
    bars = source[source["instrument_id"].isin(catalog)].copy()
    bars["date"] = pd.to_datetime(bars["ts_event"], utc=True, format="ISO8601")
    if not (bars["date"] == bars["date"].dt.normalize()).all() or not (bars["rtype"] == 35).all():
        raise ValueError("Expected UTC-midnight OHLCV-1d records.")
    bars[PRICE_COLS + ["volume"]] = bars[PRICE_COLS + ["volume"]].apply(pd.to_numeric, errors="raise")
    if not np.isfinite(bars[PRICE_COLS + ["volume"]].to_numpy()).all():
        raise ValueError("Nonfinite raw observation.")
    if (bars[PRICE_COLS] <= 0).any().any() or (bars["volume"] < 0).any() or not (bars["volume"] == np.floor(bars["volume"])).all():
        raise ValueError("Invalid raw price or volume.")
    bars["volume"] = bars["volume"].astype("int64")
    if bars.duplicated(["instrument_id", "date"]).any():
        raise ValueError("Duplicate contract/date raw observations.")
    if ((bars["high"] < bars[["open", "close"]].max(axis=1)) | (bars["low"] > bars[["open", "close"]].min(axis=1))).any():
        raise ValueError("Invalid raw OHLC ordering.")
    return bars.sort_values(["date", "instrument_id"]).reset_index(drop=True), count


# ───────────────────────────── construction ─────────────────────────────
def construct(catalog, bars, start, end, legs, roll_days=ROLL_DAYS, max_anchor_age_days=ANCHOR_AGE):
    start, end = utc(start).normalize(), utc(end).normalize()
    records = bars.to_dict("records")
    lookup = {(r["instrument_id"], r["date"]): r for r in records}
    dates = {iid: [] for iid in catalog}
    for row in records:
        dates[row["instrument_id"]].append(row["date"])
    for values in dates.values():
        values.sort()
    ranked = sorted(catalog, key=lambda iid: (catalog[iid].expiration, iid))

    def eligible(iid, decision):
        c = catalog[iid]
        return (c.known_at <= decision and c.activation <= decision and
                c.expiry_day > decision + roll_days * DAY and bool(dates[iid]) and dates[iid][0] < decision)

    def anchor(old, new, decision):
        common = set(dates[old][:bisect_left(dates[old], decision)]).intersection(
            dates[new][:bisect_left(dates[new], decision)])
        if not common:
            return None
        at = max(common)
        if decision - at > max_anchor_age_days * DAY:
            return None
        return at, lookup[(old, at)]["close"], lookup[(new, at)]["close"]

    mapping, events, schedule, exclusions = [], [], [], []
    pair, factors = None, [1.0, 1.0]
    source_dates = {r["date"] for r in records}
    for decision in pd.date_range(start, end, freq="D"):
        pool = [iid for iid in ranked if eligible(iid, decision)]
        reason, desired = "hold", None
        if pair is None:
            if len(pool) >= 2:
                desired, reason = tuple(pool[:2]), "initialize_from_prior_information"
        else:
            front, back = pair
            if front not in pool:
                later = [iid for iid in pool if catalog[iid].expiration > catalog[front].expiration]
                if len(later) >= 2:
                    desired, reason = tuple(later[:2]), "calendar_or_eligibility"
            else:
                prior = decision - DAY
                a, b = lookup.get((front, prior)), lookup.get((back, prior))
                crossover = (prior >= catalog[front].expiry_day - VOLUME_WINDOW_DAYS * DAY and back in pool
                             and a is not None and b is not None and a["volume"] > 0 and b["volume"] > a["volume"])
                chosen = back if crossover else front
                later = [iid for iid in pool if catalog[iid].expiration > catalog[chosen].expiration]
                if later:
                    desired = (chosen, later[0])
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
                    before, found = factors[leg], anchors.get(leg)
                    if found is not None:
                        factors[leg] *= found[1] / found[2]
                    vol = reason == "previous_utc_day_volume"
                    events.append({
                        "decision_time_utc": decision.isoformat(), "series": legs[leg], "reason": reason,
                        "old_instrument_id": old or "", "old_raw_symbol": catalog[old].raw_symbol if old else "",
                        "new_instrument_id": iid, "new_raw_symbol": catalog[iid].raw_symbol,
                        "new_expiration": catalog[iid].expiration.isoformat(),
                        "anchor_date": day_text(found[0]) if found else "",
                        "anchor_available_at": (found[0] + DAY).isoformat() if found else "",
                        "old_anchor_close": found[1] if found else None, "new_anchor_close": found[2] if found else None,
                        "factor_before": before, "factor_after": factors[leg],
                        "volume_observation_date": day_text(decision - DAY) if vol else "",
                        "volume_front_instrument_id": old_pair[0] if vol else "",
                        "volume_back_instrument_id": old_pair[1] if vol else "",
                        "prior_front_volume": lookup[(old_pair[0], decision - DAY)]["volume"] if vol else None,
                        "prior_back_volume": lookup[(old_pair[1], decision - DAY)]["volume"] if vol else None})
                pair = desired
        status, missing = "included", []
        if pair is None:
            status = "insufficient_eligible_contracts_with_prior_history"
        elif not all(eligible(iid, decision) for iid in pair):
            status = "no_prior_overlap_for_required_roll" if deferred else "insufficient_eligible_contracts"
        else:
            missing = [legs[leg] for leg, iid in enumerate(pair) if (iid, decision) not in lookup]
            if missing:
                status = "missing_selected_contract_bar"
        schedule.append({"date": day_text(decision), "decision_time_utc": decision.isoformat(),
                         f"{legs[0]}_instrument_id": pair[0] if pair else "",
                         f"{legs[1]}_instrument_id": pair[1] if pair else "",
                         f"{legs[0]}_raw_symbol": catalog[pair[0]].raw_symbol if pair else "",
                         f"{legs[1]}_raw_symbol": catalog[pair[1]].raw_symbol if pair else "",
                         f"{legs[0]}_adjustment_factor": factors[0], f"{legs[1]}_adjustment_factor": factors[1],
                         "change_deferred_missing_prior_anchor": deferred, "status": status})
        if status != "included":
            if decision in source_dates:
                exclusions.append({"date": day_text(decision), "reason": status, "missing_series": ",".join(missing),
                                   f"{legs[0]}_raw_symbol": catalog[pair[0]].raw_symbol if pair else "",
                                   f"{legs[1]}_raw_symbol": catalog[pair[1]].raw_symbol if pair else ""})
            continue
        if pair[0] == pair[1] or catalog[pair[0]].expiration >= catalog[pair[1]].expiration:
            raise AssertionError("The selected legs must have distinct, ordered expirations.")
        for leg, iid in enumerate(pair):
            raw, c = lookup[(iid, decision)], catalog[iid]
            entry = {"series": legs[leg], "date": day_text(decision), "decision_time_utc": decision.isoformat(),
                     "bar_available_at": (decision + DAY).isoformat(), "instrument_id": iid,
                     "raw_symbol": c.raw_symbol, "expiration": c.expiration.isoformat(),
                     "activation": c.activation.isoformat(), "metadata_known_at": c.known_at.isoformat(),
                     "definition_csv_row": c.definition_csv_row, "source_csv_row": raw.get("source_csv_row", 0),
                     "adjustment_factor": factors[leg], "volume": int(raw["volume"]), "tick_size": c.tick_size}
            for col in PRICE_COLS:
                entry["raw_" + col] = float(raw[col])
                entry[col] = round(float(raw[col]) * factors[leg], 6)
            mapping.append(entry)
    return {"mapping": pd.DataFrame(mapping), "events": pd.DataFrame(events), "schedule": pd.DataFrame(schedule),
            "exclusions": pd.DataFrame(exclusions, columns=["date", "reason", "missing_series",
                                                            f"{legs[0]}_raw_symbol", f"{legs[1]}_raw_symbol"])}


def validate(result, catalog, bars, legs, roll_days=ROLL_DAYS, max_anchor_age_days=ANCHOR_AGE):
    """Re-check every saved row against independent source lookups."""
    m = result["mapping"]
    assert not m.empty and not m.duplicated(["series", "date"]).any()
    a, b = (m[m.series == name].reset_index(drop=True) for name in legs)
    assert a.date.equals(b.date) and a.date.is_monotonic_increasing
    assert (a.instrument_id != b.instrument_id).all(), "Same contract on both legs"
    assert (pd.to_datetime(a.expiration) < pd.to_datetime(b.expiration)).all(), "Expirations not ordered"
    assert np.isfinite(m[PRICE_COLS + ["adjustment_factor"]].to_numpy()).all()
    assert (m[PRICE_COLS + ["adjustment_factor"]] > 0).all().all()
    assert (m.high >= m[["open", "close"]].max(axis=1)).all() and (m.low <= m[["open", "close"]].min(axis=1)).all()
    source = {(r["instrument_id"], r["date"]): r for r in bars.to_dict("records")}
    first_dates = bars.groupby("instrument_id").date.min().to_dict()
    max_error = 0.0
    for row in m.to_dict("records"):
        when, iid = utc(row["date"]), row["instrument_id"]
        c, raw = catalog[iid], source[(iid, when)]
        assert c.known_at <= when and c.activation <= when, "Future metadata/activation used"
        assert c.expiry_day > when + roll_days * DAY, "Contract inside expiry buffer"
        assert first_dates[iid] < when, "No prior completed trade bar"
        assert row["volume"] == raw["volume"]
        for col in PRICE_COLS:
            assert row["raw_" + col] == raw[col]
            error = abs(row[col] - raw[col] * row["adjustment_factor"])
            max_error = max(max_error, error)
            assert error <= 5.1e-7, "Adjustment arithmetic mismatch"
    events = result["events"]
    assert pd.to_datetime(events.decision_time_utc).is_monotonic_increasing
    for k, name in enumerate(legs):
        for row in events[events.series == name].to_dict("records"):
            if not row["old_instrument_id"]:
                assert row["factor_after"] == 1.0
                continue
            decision, anchor_date = utc(row["decision_time_utc"]), utc(row["anchor_date"])
            if k == 0:
                assert catalog[row["new_instrument_id"]].expiration > catalog[row["old_instrument_id"]].expiration
            assert anchor_date + DAY <= decision and decision - anchor_date <= max_anchor_age_days * DAY
            old, new = source[(row["old_instrument_id"], anchor_date)], source[(row["new_instrument_id"], anchor_date)]
            assert old["close"] == row["old_anchor_close"] and new["close"] == row["new_anchor_close"]
            assert np.isclose(row["factor_after"], row["factor_before"] * old["close"] / new["close"], rtol=1e-13)
            if row["reason"] == "previous_utc_day_volume":
                obs = utc(row["volume_observation_date"])
                assert obs + DAY == decision and obs >= catalog[row["volume_front_instrument_id"]].expiry_day - VOLUME_WINDOW_DAYS * DAY
                assert row["prior_back_volume"] > row["prior_front_volume"] > 0
    return {"all_checks_passed": True, "paired_observations": len(a), "start": a.date.iloc[0], "end": a.date.iloc[-1],
            "same_contract_dates": 0, "maximum_adjustment_rounding_error": max_error,
            "contract_change_records_including_initialization": len(events),
            "excluded_source_dates": len(result["exclusions"]),
            f"{legs[0]}_contracts_used": int(a.instrument_id.nunique()),
            f"{legs[1]}_contracts_used": int(b.instrument_id.nunique()),
            "warmup_observations_before_2023_11_20": int((a.date < "2023-11-20").sum()),
            "observations_from_2023_11_20": int((a.date >= "2023-11-20").sum())}


def check_prefixes(result, catalog, bars, legs):
    """Rebuild with future prices AND future definitions removed: earlier rows must not change."""
    checks = []
    for cutoff in ("2023-11-20", "2024-06-30", "2025-12-31"):
        stop = utc(cutoff)
        known = {iid: c for iid, c in catalog.items() if c.known_at <= stop + DAY}
        past = bars[(bars.date <= stop) & bars.instrument_id.isin(known)].copy()
        shorter = construct(known, past, START, stop, legs)
        expected = result["mapping"][result["mapping"].date <= cutoff].reset_index(drop=True)
        pd.testing.assert_frame_equal(expected, shorter["mapping"].reset_index(drop=True))
        checks.append({"cutoff_inclusive": cutoff, "exact_prefix_match": True, "paired_rows": len(expected) // 2})
    return checks


# ───────────────────────────── main ─────────────────────────────
def build(root):
    files = {}
    for schema, (rel, digest) in SOURCES[root].items():
        path = RAW / rel
        if sha256(path) != digest:
            raise ValueError(f"Checksum mismatch for {path.relative_to(ROOT)}")
        files[schema] = path
    legs = (root, root + "2")
    catalog, details, definition_count = load_definitions(files["definition"], root)
    bars, source_count = load_bars(files["ohlcv-1d"], catalog)
    bars = bars[bars.date <= utc(END)].copy()
    result = construct(catalog, bars, START, END, legs)
    report = validate(result, catalog, bars, legs)
    report["prefix_invariance_tests"] = check_prefixes(result, catalog, bars, legs)
    report.update(raw_definition_records=definition_count, raw_price_records=source_count,
                  known_outright_instrument_ids=len(catalog))
    m = result["mapping"]
    out = {}
    for role, name in SPEC[root]["outputs"].items():
        series = m[m.series == (legs[0] if role == "front" else legs[1])]
        out[f"{name}.csv"] = series[["date", *PRICE_COLS, "volume"]].to_csv(index=False, float_format="%.6f")
    audit = f"audit/{root}/"
    out[audit + "contract_mapping.csv"] = m.to_csv(index=False)
    out[audit + "roll_events.csv"] = result["events"].to_csv(index=False)
    out[audit + "contract_schedule.csv"] = result["schedule"].to_csv(index=False)
    out[audit + "excluded_dates.csv"] = result["exclusions"].to_csv(index=False)
    out[audit + "contract_catalog.csv"] = pd.DataFrame(details.values()).sort_values("expiration").to_csv(index=False)
    out[audit + "price_units.json"] = json.dumps({k: v for k, v in SPEC[root].items() if k != "outputs"}, indent=2) + "\n"
    report["output_sha256"] = {k: hashlib.sha256(v.encode()).hexdigest() for k, v in out.items()}
    out[audit + "validation_report.json"] = json.dumps(report, indent=2, default=str) + "\n"
    out[audit + "provenance.json"] = json.dumps({
        "builder": "scripts/build_cl_ho_ho2_prices.py", "builder_sha256": sha256(Path(__file__)),
        "source_files": {s: str(p.relative_to(ROOT)) for s, p in files.items()},
        "source_sha256": {s: d for s, (_, d) in SOURCES[root].items()},
        "requested_start": START, "requested_end_inclusive": END, "roll_days": ROLL_DAYS,
        "max_anchor_age_days": ANCHOR_AGE, "volume_window_days": VOLUME_WINDOW_DAYS,
        "outputs": SPEC[root]["outputs"]}, indent=2) + "\n"
    return out, report


def main():
    everything = {}
    for root in ("CL", "HO"):
        files, report = build(root)
        print(root, {k: report[k] for k in ("paired_observations", "start", "end", "excluded_source_dates")})
        everything.update(files)
    existing = [n for n in everything if (OUTPUT / n).exists()]
    if existing:
        raise FileExistsError(f"Refusing to overwrite: {existing}")
    for name, content in everything.items():
        path = OUTPUT / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", newline="") as fh:
            fh.write(content)
    print("Wrote", len(everything), "files under", OUTPUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
