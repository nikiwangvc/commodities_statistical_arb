"""Replay every publication day against the reviewed control and V1 artifacts."""
from __future__ import annotations

import argparse
import math
import sys
from datetime import date
from pathlib import Path

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.engine.data.math_utils import dollar_neutral_qty
from scripts.paper.daily_signal import (
    ACTIONS, DAY, EXITS, SIGNAL_FIELDS, TICKET_FIELDS, Model, PaperReplay, PublishedBars,
    load_config, ticket_rows, write_csv,
)

TX_ACTIONS = dict(entry="entry", exit="exit", stop_loss="stop", max_holding_period="time_exit")


def iso(value):
    return date.fromisoformat(value)


def historical_transactions(replay, decisions, start, end):
    """Resolve reference fills at the offline roll-v2 close for comparison."""
    roots = replay.roots
    series = replay.series
    inventory = {}
    pending = None
    events = []
    for stamp in pd.date_range(start, end):
        day = stamp.date()
        fronts = {root: series[root].fronts.get(day) for root in roots}
        paired = all(fronts.values())
        fill = pending if paired else None
        if fill and fill.action in EXITS:
            for root, (contract, qty) in inventory.items():
                events.append((day, root, contract, -qty, "exit", fill.day))
            inventory.clear()
        for root, (old, qty) in list(inventory.items()):
            if fronts[root] and old != fronts[root].after:
                new = fronts[root].after
                events.append((day, root, old, -qty, "roll_close", None))
                events.append((day, root, new, qty, "roll_open", None))
                inventory[root] = new, qty
        if fill and fill.action.startswith("enter_"):
            for root, qty in zip(roots, fill.target):
                contract = fronts[root].after
                inventory[root] = contract, qty
                events.append((day, root, contract, qty, "entry", fill.day))
        if paired:
            pending = None
        decision = decisions.get(day)
        if decision and decision.action not in {"none", "hold"}:
            pending = decision
    return events


def paper_transactions(results):
    rows = {}
    for result in results:
        for order in result.filled:
            day = result.row["run_date"] - DAY
            reason, signal = order.reason, order.signal_day
            if reason == "roll":
                signal = None
                reason = "roll_open" if order.symbol in result.expected else "roll_close"
            elif reason in EXITS:
                reason = "exit"
            rows[day, order.product, order.symbol, order.qty > 0, reason, signal] = abs(order.qty)
    return rows


def audit_price_basis(replay, audit, decisions, prices_dir):
    """Compare native control levels and rerun the same mixins on those levels."""
    model = Model(replay.cfg, replay.pair, cap=False)
    prices = []
    for root in replay.roots:
        control = pd.read_csv(prices_dir / f"{root}.csv", float_precision="round_trip")
        observed = dict(zip(map(iso, control.date), control.close))
        series = replay.series[root]
        aligned = observed.keys() & series.fronts.keys()
        equal = sum(round(series.fronts[day].index_price / series.level_factor, 6) == observed[day]
                    for day in aligned)
        print(f"  {root}: rebased causal closes rounding to control levels {equal}/{len(aligned)} "
              f"(control dates {len(observed)}, causal dates {len(series.fronts)})")
        prices.append(observed)
    z_matches = beta_matches = 0
    for row in audit.itertuples():
        day = row.date.date()
        synthetic = tuple(prices_leg[day] for prices_leg in prices)
        raw = decisions[day].raw if day in decisions else synthetic
        result = model.step(day, synthetic, raw)
        if pd.notna(row.z):
            beta_matches += math.isclose(result.beta, row.beta, rel_tol=1e-9)
            z_matches += math.isclose(result.z, row.z, rel_tol=1e-9)
    print(f"  rerun on archived control levels: z {z_matches}, beta {beta_matches} at 1e-9 relative")


def audit_pair(replay, decisions, results, reference, v1, prices_dir, start, end, dest):
    name = replay.pair["name"]
    control = reference / name
    full_audit = pd.read_csv(control / "decision_audit.csv", parse_dates=["date"])
    audit = full_audit[(full_audit.date.dt.date >= start) & (full_audit.date.dt.date <= end)]
    audit = audit[(audit.date.dt.date >= start) & (audit.date.dt.date <= end)]
    expected = {row.date.date(): row for row in audit.itertuples()}
    variances = []
    actions = z_match = beta_match = 0
    max_z = max_beta = 0.0
    for day in sorted(set(decisions) | set(expected)):
        d, e = decisions.get(day), expected.get(day)
        if not d or not e:
            variances.append(dict(date=day, field="paired_bar", actual=bool(d), expected=bool(e)))
            continue
        action = ACTIONS.get(e.outcome, "hold" if e.in_position_before else "none")
        for field, actual, target in (("action", d.action, action), ("z", d.z, e.z), ("beta", d.beta, e.beta)):
            equal = actual == target if field == "action" else (
                pd.isna(actual) and pd.isna(target) or
                pd.notna(actual) and pd.notna(target) and math.isclose(actual, target, rel_tol=1e-9)
            )
            if field == "action":
                actions += equal
            elif pd.notna(actual) and pd.notna(target):
                error = abs(actual - target) / abs(target) if target else math.inf
                if field == "z":
                    max_z = max(max_z, error)
                    z_match += equal
                else:
                    max_beta = max(max_beta, error)
                    beta_match += equal
            if not equal:
                variances.append(dict(date=day, field=field, actual=actual, expected=target))
    write_csv(dest / "decision_variances.csv", ["date", "field", "actual", "expected"], variances)

    submissions = pd.read_csv(control / "submissions.csv")
    native = pd.read_csv(v1 / name / "fills.csv")
    native_qty = native.groupby(["source_date", "instrument_id", "side"]).last_qty.sum()
    sub_qty = submissions.set_index(["submitted_source_date", "instrument_id", "side"]).qty
    v1_match = native_qty.sort_index().equals(sub_qty.sort_index())
    observed = [(d.day, d.action) for d in decisions.values() if d.action not in {"hold", "none"}]
    expected_actions = []
    for signal, rows in submissions.groupby("signal_date", sort=False):
        first = rows[rows.instrument_id == replay.roots[0] + ".SIM"].iloc[0]
        action = TX_ACTIONS[first.reason]
        if action == "entry":
            action = "enter_long" if first.side == "BUY" else "enter_short"
        expected_actions.append((iso(signal), action))

    actual_tx = pd.read_csv(control / "actual_transactions.csv")
    reference_events = {
        (iso(r.date), r.product, r.contract, r.signed_qty > 0, r.reason,
         None if pd.isna(r.source_signal_date) else iso(r.source_signal_date)): abs(int(r.signed_qty))
        for r in actual_tx.itertuples()
    }
    events = historical_transactions(replay, decisions, start, end)
    offline_events = {(day, root, symbol, qty > 0, reason, signal): abs(qty)
                      for day, root, symbol, qty, reason, signal in events}
    paper_events = paper_transactions(results)
    diagnostics = []
    keys = set(reference_events) | set(offline_events) | set(paper_events)
    for key in sorted(keys, key=lambda key: (*key[:-1], key[-1] or date.min)):
        day, root, symbol, buy, reason, signal = key
        qty = offline_events.get(key)
        native = reference_events.get(key)
        diagnostics.append(dict(
            date=day, product=root, contract=symbol, side="BUY" if buy else "SELL",
            reason=reason, signal_date=signal, raw_qty=qty, native_qty=native, paper_qty=paper_events.get(key),
            basis=("raw_signal_close_and_fixed_account_notional" if qty is not None and native is not None
                   else "event_key_mismatch"),
        ))
    write_csv(dest / "transactions_compare.csv", list(diagnostics[0]) if diagnostics else
              "date product contract side reason signal_date raw_qty native_qty paper_qty basis".split(), diagnostics)
    sizing = pd.read_csv(control / "sizing_audit.csv")
    params = replay.cfg["params"]
    sizes = []
    for row in sizing.itertuples():
        signal = decisions.get(iso(row.signal_date))
        if not signal:
            continue
        raw_a, raw_b = signal.raw
        mult_a, mult_b = replay.pair["multipliers"]
        using_native_nav = dollar_neutral_qty(row.nav_usd, params["risk_pct"],
                                             params["stop_loss_z"] - params["entry_z"], row.sigma,
                                             raw_a, mult_a, raw_b, mult_b, row.beta)
        sizes.append(dict(signal_date=row.signal_date, raw_close_a=raw_a, raw_close_b=raw_b,
                          native_close_a=row.price_a, native_close_b=row.price_b,
                          native_nav=row.nav_usd, fixed_notional=replay.model.nav,
                          native_qty_a=row.qty_a, native_qty_b=row.qty_b,
                          raw_same_nav_qty_a=round(using_native_nav[0]),
                          raw_same_nav_qty_b=round(using_native_nav[1]),
                          raw_qty_a=abs(signal.target[0]), raw_qty_b=abs(signal.target[1])))
    if sizes:
        write_csv(dest / "entry_sizing_compare.csv", list(sizes[0]), sizes)
    print(f"{name}: paired {len(decisions)}/{len(expected)}, action {actions}/{len(expected)}, "
          f"z {z_match}/{len(expected)} (max rel {max_z:.12g}), "
          f"beta {beta_match}/{len(expected)} (max rel {max_beta:.12g})")
    print(f"  action dates and directions: {observed} vs {expected_actions}")
    print(f"  offline close event keys: {len(set(offline_events) & set(reference_events))}/"
          f"{len(reference_events)}, computed {len(offline_events)}; V1 fills vs control submissions {v1_match}")
    print(f"  causal paper event keys: {len(paper_events.keys() & reference_events.keys())}/"
          f"{len(reference_events)}, computed {len(paper_events)}")
    audit_price_basis(replay, full_audit[full_audit.date.dt.date <= end], decisions, prices_dir)
    return (not variances and observed == expected_actions and reference_events.keys() == offline_events.keys()
            and paper_events.keys() == reference_events.keys() and v1_match)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dated-bars", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--v1-config", type=Path,
                        default=Path("src/config/replication/pdf14_cb_csc_zo_v1.json"))
    parser.add_argument("--control-dir", type=Path, required=True, help="Path to corrected_v3/v1_control")
    parser.add_argument("--control-prices-dir", type=Path, required=True)
    parser.add_argument("--v1-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args()
    cfg, config_hash = load_config(args.config)
    v1_cfg, v1_hash = load_config(args.v1_config)
    v1_cfg.update(name="main", account_notional=v1_cfg["initial_cash"])
    eval_start = iso(v1_cfg["evaluation_start"])
    eval_end = iso(v1_cfg["evaluation_end"])
    passed = True
    for cap in (False, True):
        mode_cfg, digest = (cfg, config_hash) if cap else (v1_cfg, v1_hash)
        roots = sorted({root for pair in mode_cfg["pairs"] for root in pair["assets"]})
        data = PublishedBars([args.dated_bars], eval_end + DAY, roots,
                             drop_weekends=mode_cfg["drop_weekend_rows"])
        start = min(data.by_available)
        for pair in mode_cfg["pairs"]:
            dest = args.out_dir / ("cap" if cap else "uncapped") / pair["name"]
            dest.mkdir(parents=True, exist_ok=True)
            replay = PaperReplay(mode_cfg, pair, cap=cap)
            results, decisions = [], {}
            for stamp in pd.date_range(start, eval_end + DAY):
                day = stamp.date()
                result = replay.publish(day, data.by_available.get(day, []), data.digest(day), digest)
                if day < eval_start + DAY:
                    continue
                results.append(result)
                if result.decision is not None:
                    decisions[day - DAY] = result.decision
            write_csv(dest / "signal_log.csv", SIGNAL_FIELDS, [r.row for r in results])
            write_csv(dest / "order_ticket.csv", TICKET_FIELDS,
                      [row for result in results for row in ticket_rows(result, pair)])
            if not cap:
                passed = audit_pair(replay, decisions, results, args.control_dir, args.v1_dir,
                                    args.control_prices_dir, eval_start, eval_end, dest) and passed
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
