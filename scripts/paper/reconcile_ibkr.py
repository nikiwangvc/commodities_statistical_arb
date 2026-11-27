"""Reconcile a single paper account and dated-contract replay from local files."""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from zoneinfo import ZoneInfo

if __package__:
    from .ibkr_mapping import (BASE_FILLS, CENT, NAV, ORDERS, POSITIONS, PRICE_AUDIT,
                               decimal, manual_ref, normalize_price, read_manual_map, write_csv)
else:
    from ibkr_mapping import (BASE_FILLS, CENT, NAV, ORDERS, POSITIONS, PRICE_AUDIT,
                              decimal, manual_ref, normalize_price, read_manual_map, write_csv)

SIGNALS = ("run_date version pair leg_a leg_b contract_a contract_b bar_date z entry_z exit_z stop_z "
           "beta mu sigma halflife johansen_pass halflife_pass action block_reason z_distance_to_entry "
           "current_qty_a current_qty_b target_qty_a target_qty_b config_sha256 data_sha256").split()
TICKETS = ("ticket_id run_date version pair leg local_symbol exchange currency multiplier side qty "
           "order_type ref_price reason signal_bar_date").split()
TRANSACTIONS = "date contract signed_qty price fee reason".split()
DEVIATIONS = "date version pair order_ref step category code expected actual".split()
POSITION_DIFF = ("date local_symbol strategy_qty manual_qty unattributed_qty replay_qty strategy_minus_replay "
                 "expected_broker_qty observed_broker_qty broker_residual").split()
PNL_DIFF = ("date strategy_gross strategy_fees strategy_pnl strategy_equity replay_pnl replay_equity "
            "pnl_diff equity_diff manual_pnl unattributed_pnl expected_account_pnl broker_equity "
            "broker_pnl broker_pnl_residual broker_equity_residual").split()
EXPOSURE = "date version pair leg local_symbol expected_qty filled_qty residual_qty classification".split()
ORDER_SUMMARY = ("date version pair order_ref order_ids scope local_symbol side ticket_qty filled_qty executions vwap "
                 "benchmark_price adverse_slippage_cost commission status why_held error_text").split()
CONTEXT = {"evaluation_start", "evaluation_end", "warmup_start", "warmup_bars",
           "starting_snapshot_sha256", "initial_equity", "data_sha256", "config_sha256"}
FILL_PRICING = "date exec_id order_ref local_symbol price multiplier".split() + PRICE_AUDIT


def read_csv(path, required):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if missing := set(required) - set(reader.fieldnames or ()):
            raise ValueError(f"Required CSV columns missing in {Path(path).name}: {', '.join(sorted(missing))}")
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError(f"Malformed CSV rows in {Path(path).name}")
        return rows


def index(rows, columns):
    result = {}
    for row in rows:
        identity = tuple(row[column] for column in columns)
        if identity in result:
            raise ValueError(f"Duplicate CSV key ({', '.join(columns)})")
        result[identity] = row
    return result


def optional_number(value):
    return decimal(value) if value else None


def difference(actual, expected):
    return actual - expected if actual is not None and expected is not None else None


def snapshot_sha256(path):
    """Hash snapshot CSV bytes with LF line endings for portable replay contexts."""
    return sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def price_cost(qty, mark, price, multiplier):
    return qty * (mark - price) * multiplier


def cash_book(days, starting, events, marks, multipliers, report, scope):
    """Mark carried dated positions, then book each signed execution at its own mark.

    The transaction adjustment is additive within a contract. No OLD/NEW price
    gap enters P&L, and an incomplete roll leaves the actual OLD/NEW balances.
    """
    quantities = Counter(starting)
    previous = {}
    first_day = days[0]
    for (day, contract), close in sorted(marks.items()):
        if day < first_day:
            previous[contract] = close
    positions, daily = {}, {}
    for day in days:
        gross, fees = Decimal(0), Decimal(0)
        missing = set()
        for contract, qty in quantities.items():
            if not qty:
                continue
            close = marks.get((day, contract))
            if close is None or contract not in previous or contract not in multipliers:
                missing.add(contract)
            else:
                gross += price_cost(qty, close, previous[contract], multipliers[contract])
        for contract, qty, price, fee in events.get(day, []):
            close = marks.get((day, contract))
            if close is None or contract not in multipliers:
                missing.add(contract)
            else:
                gross += price_cost(qty, close, price, multipliers[contract])
            fees = fees + fee if fees is not None and fee is not None else None
            quantities[contract] += qty
        if missing:
            report(day, "pnl", "data", "missing_mark_or_multiplier", scope, ", ".join(sorted(missing)))
        for contract in quantities:
            if (day, contract) in marks:
                previous[contract] = marks[day, contract]
            else:
                previous.pop(contract, None)
        positions[day] = quantities.copy()
        daily[day] = (gross if not missing else None, fees, gross - fees if not missing and fees is not None else None)
    return positions, daily


def qty_signed(side, quantity):
    if side not in {"BUY", "SELL"} or quantity <= 0:
        raise ValueError("Order/fill side and quantity must be BUY/SELL and positive")
    return quantity if side == "BUY" else -quantity


def run(args):
    deviations, exposure, summaries = [], [], []

    def report(day, step, category, code, expected="", actual="", *, version="", pair="", ref=""):
        deviations.append(dict(zip(DEVIATIONS, (day, version, pair, ref, step, category, code, expected, actual))))

    def for_row(row, step, category, code, expected="", actual=""):
        report(row["run_date"], step, category, code, expected, actual,
               version=row["version"], pair=row["pair"], ref=row.get("ticket_id", ""))

    strategy_version = args.version
    signals = index(read_csv(args.signals, SIGNALS), ["run_date", "version", "pair"])
    replay = Path(args.replay)
    replay_signals = index(read_csv(replay / "signal_log.csv", SIGNALS), ["run_date", "version", "pair"])
    tickets = {key[0]: row for key, row in index(read_csv(args.tickets, TICKETS), ["ticket_id"]).items()}
    positions_input = read_csv(args.start_positions, POSITIONS)
    positions_input_index = index(positions_input, ["local_symbol"])
    starting = {key[0]: decimal(row["qty"]) for key, row in positions_input_index.items()}
    replay_context = json.loads((replay / "context.json").read_text(encoding="utf-8-sig"))
    live_context = json.loads(Path(args.context).read_text(encoding="utf-8-sig"))
    for context in (live_context, replay_context):
        if CONTEXT - context.keys():
            raise ValueError("Context must identify evaluation dates, warm-up, starting snapshot/equity and data/config hashes")
    if snapshot_sha256(args.start_positions) != live_context["starting_snapshot_sha256"]:
        raise ValueError("Starting snapshot bytes do not match paper context hash")
    if replay_context != live_context:
        for key in sorted(live_context.keys() | replay_context.keys()):
            if live_context.get(key) != replay_context.get(key):
                report("", "replay", "data", "context_mismatch", key)
    comparable = replay_context == live_context
    initial = decimal(live_context["initial_equity"])
    start, end = live_context["evaluation_start"], live_context["evaluation_end"]
    if any(row["as_of"] >= start for row in positions_input):
        raise ValueError("Starting position snapshot must predate the evaluation window")

    numeric_signals = set("z entry_z exit_z stop_z beta mu sigma halflife z_distance_to_entry current_qty_a current_qty_b target_qty_a target_qty_b".split())
    for key in sorted(signals.keys() | replay_signals.keys()):
        paper, baseline = signals.get(key), replay_signals.get(key)
        if paper is None or baseline is None:
            for_row(paper or baseline, "signal", "data", "missing_signal", bool(baseline), bool(paper))
            continue
        for name in SIGNALS[3:]:
            actual, expected = paper[name], baseline[name]
            if name in numeric_signals and actual and expected:
                matches = abs(decimal(actual) - decimal(expected)) <= Decimal("0.000000001")
            else:
                matches = actual == expected
            if not matches:
                category = "timing" if name == "bar_date" else "sizing" if name.startswith(("target_qty", "current_qty")) else "data"
                for_row(paper, "signal", category, name, expected, actual)
        for name in ("data_sha256", "config_sha256"):
            if paper["version"] == strategy_version and paper[name] != live_context[name]:
                for_row(paper, "signal", "data", "context_" + name)
                comparable = False

    daily_rows = index(read_csv(replay / "actual_daily_union.csv", ["date", "net_pnl", "equity"]), ["date"])
    replay_daily = {key[0]: row for key, row in daily_rows.items() if start <= key[0] <= end}
    if not replay_daily or min(replay_daily) != start or max(replay_daily) != end:
        raise ValueError("Replay union equity must cover both evaluation endpoints")
    transactions = read_csv(replay / "actual_transactions.csv", TRANSACTIONS)
    tx_by_day, tx_by_ref, tx_by_shape = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in transactions:
        day = row["date"]
        if not start <= day <= end:
            continue
        signed = decimal(row["signed_qty"])
        if not signed:
            raise ValueError("Replay transaction quantity must be nonzero")
        row["signed"] = signed
        tx_by_day[day].append(row)
        if row.get("ticket_id"):
            tx_by_ref[row["ticket_id"]].append(row)
        tx_by_shape[day, row["contract"], "BUY" if signed > 0 else "SELL"].append(row)

    marks = {}
    multipliers = {}
    for (day, contract), row in index(read_csv(args.marks, ["date", "local_symbol", "close", "multiplier"]),
                                      ["date", "local_symbol"]).items():
        close, mult = decimal(row["close"]), decimal(row["multiplier"])
        if mult <= 0 or multipliers.setdefault(contract, mult) != mult:
            raise ValueError("Conflicting or nonpositive dated-market multipliers")
        marks[day, contract] = close

    orders = defaultdict(list)
    broker_orders = read_csv(args.orders, ORDERS)
    broker_fills = read_csv(args.fills, BASE_FILLS)
    manual = read_manual_map(getattr(args, "manual_map", None))
    matches_by_order_id = defaultdict(set)
    for row in broker_orders + broker_fills:
        row["order_ref"] = manual_ref(row["order_ref"], row["order_id"], row.get("perm_id", ""), manual)
        if row["order_id"] and row["order_ref"]:
            matches_by_order_id[row["order_id"]].add(row["order_ref"])

    def matched_ref(row):
        ref = row["order_ref"]
        if not ref:
            refs = matches_by_order_id.get(row["order_id"], set())
            ref = next(iter(refs)) if len(refs) == 1 else ""
        if ref.endswith("-R1") and ref not in tickets and ref[:-3] in tickets:
            return ref[:-3]
        return ref

    def broker_key(row, fallback=""):
        ref = matched_ref(row)
        return ref, "" if ref else row["order_id"] or fallback

    for row in broker_orders:
        orders[broker_key(row)].append(row)
    zone = ZoneInfo(args.trade_timezone)
    fills = defaultdict(list)
    fill_pricing = []
    trade_days = set()
    seen = {}
    for row in broker_fills:
        exec_id = row["exec_id"]
        if not exec_id:
            raise ValueError("Normalized executions require exec_id")
        if exec_id in seen:
            if seen[exec_id] != row:
                raise ValueError("Conflicting duplicate execution ID")
            continue
        seen[exec_id] = row.copy()
        timestamp = datetime.fromisoformat(row["trade_datetime_utc"].replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            raise ValueError("Normalized timestamp must have a UTC offset")
        day = timestamp.astimezone(zone).date().isoformat()
        if not start <= day <= end:
            continue
        identity = broker_key(row, exec_id)
        ref = identity[0]
        if row["is_manual_test"].lower() not in {"true", "false"} or (
            row["order_ref"] and (row["is_manual_test"].lower() == "true") != row["order_ref"].startswith("TEST-")
        ):
            raise ValueError("Manual-test flag conflicts with normalized Order Ref")
        qty = qty_signed(row["side"], decimal(row["qty"]))
        fee = optional_number(row["commission"])
        if row["currency"] != args.currency:
            raise ValueError("Non-ledger currency execution requires currency conversion before reconciliation")
        mult = decimal(row["multiplier"])
        price = decimal(row["price"])
        symbol = row["local_symbol"]
        if any(column in row for column in PRICE_AUDIT):
            try:
                checked = normalize_price(
                    symbol, decimal(row.get("ibkr_price")), decimal(row.get("ibkr_multiplier")),
                    marks.get((day, symbol)), row.get("price_magnifier"), manual=row["order_ref"].startswith("TEST-"),
                )
                expected = price * mult
                if (checked["price_basis"] != row.get("price_basis")
                        or checked["price"] != price or checked["multiplier"] != mult
                        or abs(decimal(row.get("ibkr_notional")) - checked["ibkr_notional"]) > CENT
                        or abs(decimal(row.get("ibkr_notional")) - expected) > CENT
                        or abs(decimal(row.get("notional")) - expected) > CENT):
                    raise ValueError("Normalized price basis or notional disagrees with IBKR inputs")
            except ValueError as error:
                raise ValueError(f"{exec_id} ({symbol}, {day}): {error}") from None
            pricing = {column: row[column] for column in PRICE_AUDIT}
        else:
            pricing = dict(price_basis="legacy_unverified", notional=price * mult)
        fill_pricing.append(dict(date=day, exec_id=exec_id, order_ref=ref, local_symbol=symbol,
                                 price=price, multiplier=mult, **pricing))
        if multipliers.get(row["local_symbol"]) != mult:
            report(day, "fill", "data", "multiplier", multipliers.get(row["local_symbol"]), mult, ref=ref)
        row.update(day=day, signed=qty, decimal_price=price, fee=fee)
        fills[identity].append(row)
        trade_days.add(day)
        if fee is None:
            report(day, "commission", "fees", "missing_commission", ref=ref)

    candidates = defaultdict(list)
    for ref, ticket in tickets.items():
        if not ref or ref.startswith("TEST-"):
            raise ValueError("Strategy ticket IDs must be nonempty and outside the TEST- namespace")
        key = tuple(ticket[name] for name in ("run_date", "version", "pair"))
        candidates[key].append(ticket)
        if not start <= ticket["run_date"] <= end:
            continue
        if key not in signals:
            for_row(ticket, "ticket", "data", "ticket_without_signal")

    # Check ticket deltas in the actual contracts. A roll can have two orders
    # on one strategy leg, whose signed delta can be zero in product units.
    for key, signal in signals.items():
        if not start <= signal["run_date"] <= end:
            continue
        for leg in ("a", "b"):
            current = decimal(signal[f"current_qty_{leg}"])
            target = decimal(signal[f"target_qty_{leg}"])
            contract = signal[f"contract_{leg}"]
            leg_tickets = [t for t in candidates[key] if t["leg"] == leg]
            delta = sum(qty_signed(t["side"], decimal(t["qty"])) for t in leg_tickets)
            if delta != target - current:
                for_row(signal, "target", "sizing", f"ticket_delta_{leg}", target - current, delta)
            if signal["action"] in {"hold", "none"} and leg_tickets:
                for_row(signal, "ticket", "sizing", f"unexpected_ticket_{leg}", 0, len(leg_tickets))
            if signal["action"] in {"enter_long", "enter_short", "roll"}:
                for ticket in leg_tickets:
                    if ticket["reason"] == "entry" and ticket["local_symbol"] != contract:
                        for_row(ticket, "ticket", "sizing", "entry_contract", contract, ticket["local_symbol"])
                if signal["action"] == "roll" and current and target:
                    into_new = sum(qty_signed(t["side"], decimal(t["qty"])) for t in leg_tickets
                                   if t["local_symbol"] == contract)
                    if leg_tickets and (len({t["local_symbol"] for t in leg_tickets}) < 2 or into_new != target):
                        for_row(signal, "target", "sizing", f"roll_contract_delta_{leg}", target, into_new)
        for ticket in candidates[key]:
            if ticket["leg"] not in {"a", "b"}:
                raise ValueError("Ticket leg must be a or b")
            if ticket["signal_bar_date"] != signal["bar_date"]:
                for_row(ticket, "ticket", "timing", "signal_bar_date", signal["bar_date"], ticket["signal_bar_date"])

    events = {scope: defaultdict(list) for scope in ("strategy", "manual", "unattributed", "replay")}
    for day, rows in tx_by_day.items():
        for row in rows:
            events["replay"][day].append((row["contract"], row["signed"], decimal(row["price"]),
                                          decimal(row["fee"]) + decimal(row.get("slippage") or 0)
                                          + decimal(row.get("financing") or 0)))
    participation = defaultdict(dict)
    valid_fills_by_ticket = {}
    fill_dates_by_ticket = {}
    matched_transactions = set()
    for identity in sorted({(ref, "") for ref in tickets} | fills.keys() | orders.keys()):
        ref, _ = identity
        ticket = tickets.get(ref)
        executions, order_rows = fills[identity], orders[identity]
        if ticket and not start <= ticket["run_date"] <= end and not executions:
            continue
        if ticket and ticket["version"] != strategy_version and not executions and not order_rows:
            continue
        scope = "manual" if ref.startswith("TEST-") else (
            "strategy" if ticket and ticket["version"] == strategy_version else "unattributed"
        )
        day = ticket["run_date"] if ticket else min((r["day"] for r in executions), default="")
        version = ticket["version"] if ticket else ""
        pair = ticket["pair"] if ticket else ""

        def deviation(step, category, code, expected="", actual=""):
            report(day, step, category, code, expected, actual, version=version, pair=pair, ref=ref)

        states = sorted({row["status"] for row in order_rows if row["status"]})
        for row in executions:
            events[scope][row["day"]].append((row["local_symbol"], row["signed"], row["decimal_price"], row["fee"]))
        if scope == "unattributed" and (executions or order_rows):
            deviation("order", "unexplained", "unmatched_order_reference")
        if ticket and ticket["version"] != strategy_version and (executions or order_rows):
            deviation("order", "execution", "non_strategy_version")
        good = executions
        if ticket:
            good = [row for row in executions if (row["local_symbol"], row["side"], row["currency"], decimal(row["multiplier"]))
                    == (ticket["local_symbol"], ticket["side"], ticket["currency"], decimal(ticket["multiplier"]))]
            if len(good) != len(executions):
                deviation("fill", "execution", "fill_contract_side_currency_or_multiplier", len(executions), len(good))
        actual = sum(abs(row["signed"]) for row in good)
        vwap = sum(abs(row["signed"]) * row["decimal_price"] for row in good) / actual if actual else None
        fees = sum(row["fee"] for row in executions) if all(row["fee"] is not None for row in executions) else None
        expected = decimal(ticket["qty"]) if ticket else None
        summary = dict(date=day, version=version, pair=pair, order_ref=ref, scope=scope,
                       order_ids="/".join(sorted({row["order_id"] for row in executions + order_rows if row["order_id"]})),
                       local_symbol=ticket["local_symbol"] if ticket else "/".join(sorted({r["local_symbol"] for r in executions})),
                       side=ticket["side"] if ticket else "/".join(sorted({r["side"] for r in executions})),
                       ticket_qty=expected, filled_qty=actual, executions=len(executions), vwap=vwap, commission=fees,
                       status="/".join(states))
        for field in ("why_held", "error_text"):
            summary[field] = " / ".join(sorted({row[field] for row in order_rows if row[field]}))
        summaries.append(summary)
        expected_fee = sum(abs(row["signed"]) for row in executions) * args.fee
        if fees is not None and abs(fees - expected_fee) > CENT:
            deviation("commission", "fees", "commission_difference", expected_fee, fees)
        negative_states = [state for state in states if state.lower().replace(" ", "") in
                           {"cancelled", "canceled", "apicancelled", "inactive", "rejected"}]
        if negative_states:
            deviation("order", "execution", "rejection_or_cancellation", "working/filled", "/".join(negative_states))
        if scope != "strategy":
            continue
        valid_fills_by_ticket[ref] = good
        participation[day, version, pair][ref] = actual
        if actual != expected:
            code = "zero_fill" if actual == 0 else "partial_fill" if actual < expected else "overfill"
            deviation("fill", "execution", code, expected, actual)
        candidates_for_ticket = tx_by_ref.get(ref) or tx_by_shape[day, ticket["local_symbol"], ticket["side"]]
        if not candidates_for_ticket and ticket["reason"] != "roll":
            candidates_for_ticket = [row for row in transactions if row.get("source_signal_date") == ticket["signal_bar_date"]
                                     and row["contract"] == ticket["local_symbol"] and
                                     (row.get("pair") or pair) == pair and "signed" in row and
                                     (row["signed"] > 0) == (ticket["side"] == "BUY")]
        candidates_for_ticket = [row for row in candidates_for_ticket if
                                 (row.get("pair") or pair) == pair and
                                 (row.get("ticket_id") or ref) == ref and
                                 (row["reason"] == ticket["reason"] or
                                  row["reason"].startswith("roll") and ticket["reason"] == "roll" or
                                  row["reason"] == "exit" and ticket["reason"] in {"stop", "time_exit"})]
        if len(candidates_for_ticket) != 1 or id(candidates_for_ticket[0]) in matched_transactions:
            deviation("replay", "data", "replay_transaction_missing_or_ambiguous", 1, len(candidates_for_ticket))
            benchmark_day = day
        else:
            baseline = candidates_for_ticket[0]
            matched_transactions.add(id(baseline))
            benchmark_day = baseline["date"]
            if baseline["contract"] != ticket["local_symbol"] or (baseline["signed"] > 0) != (ticket["side"] == "BUY"):
                deviation("ticket", "sizing", "replay_contract_or_side", baseline["contract"], ticket["local_symbol"])
            if expected != abs(baseline["signed"]):
                deviation("ticket", "sizing", "replay_order_qty", abs(baseline["signed"]), expected)
            if vwap is not None and comparable:
                sign = 1 if ticket["side"] == "BUY" else -1
                price = decimal(baseline["price"])
                benchmark = price + sign * abs(price) * args.slippage_bps / 10000
                summary["benchmark_price"] = benchmark
                summary["adverse_slippage_cost"] = sign * (vwap - benchmark) * actual * decimal(ticket["multiplier"])
                if vwap != benchmark:
                    deviation("fill", "execution", "execution_slippage", benchmark, vwap)
        if good and any(row["day"] != benchmark_day for row in good):
            deviation("fill", "timing", "execution_date", benchmark_day, ", ".join(sorted({row["day"] for row in good})))
        fill_dates_by_ticket[ref] = benchmark_day
        submitted_dates = {datetime.fromisoformat(r["submitted_datetime_utc"].replace("Z", "+00:00")).astimezone(zone)
                           .date().isoformat() for r in order_rows if r["submitted_datetime_utc"]}
        if any(submitted < day or submitted > benchmark_day for submitted in submitted_dates):
            deviation("order", "timing", "submission_date", f"{day} through {benchmark_day}",
                      ", ".join(sorted(submitted_dates)))
    for day, rows in tx_by_day.items():
        for row in rows:
            if id(row) not in matched_transactions:
                report(day, "replay", "execution", "replay_transaction_without_ticket",
                       row["contract"], row["signed"], pair=row.get("pair", ""))

    for (day, version, pair), quantities in sorted(participation.items()):
        group = [tickets[ref] for ref in quantities]
        due = max(fill_dates_by_ticket[ref] for ref in quantities)
        for observation in sorted({due} | {r["day"] for ref in quantities for r in valid_fills_by_ticket[ref] if r["day"] >= due}):
            executed = {ref: sum(abs(row["signed"]) for row in valid_fills_by_ticket[ref] if row["day"] <= observation)
                        for ref in quantities}
            ratios = [executed[t["ticket_id"]] / decimal(t["qty"]) for t in group]
            if all(ratio == 1 for ratio in ratios):
                continue
            code = ("one_leg" if min(ratios) == 0 < max(ratios) else
                    "uneven_fill" if min(ratios) != max(ratios) else "incomplete_group")
            report(observation, "exposure", "execution", code, version=version, pair=pair)
            for ticket in group:
                expected = qty_signed(ticket["side"], decimal(ticket["qty"]))
                actual = executed[ticket["ticket_id"]] * (1 if expected > 0 else -1)
                exposure.append(dict(zip(EXPOSURE, (observation, version, pair, ticket["leg"],
                                                    ticket["local_symbol"], expected, actual, actual - expected, code))))

    snapshots = index(read_csv(args.positions, POSITIONS), ["as_of", "local_symbol"])
    broker_nav = {key[0]: row for key, row in index(read_csv(args.nav, NAV), ["date"]).items()}
    snapshot_dates = {day for day, _ in snapshots}
    if args.position_dates:
        snapshot_dates.update(key[0] for key in index(read_csv(args.position_dates, ["date"]), ["date"]))
    days = sorted(day for day in set(replay_daily).union(trade_days, snapshot_dates, broker_nav) if start <= day <= end)
    books = {scope: cash_book(days, starting if scope in {"strategy", "replay"} else {}, daily,
                             marks, multipliers, report, scope) for scope, daily in events.items()}
    position_diff, pnl_diff = [], []
    strategy_equity, expected_account_equity, previous_nav, replay_equity = initial, initial, initial, initial
    for day in days:
        broker_row = broker_nav.get(day)
        if broker_row and broker_row["currency"] != args.currency:
            raise ValueError("Broker NAV must be in ledger currency")
        broker_equity = decimal(broker_row["equity"]) if broker_row else None
        flow = decimal(broker_row["external_flow"]) if broker_row else None
        broker_pnl = difference(broker_equity, previous_nav)
        broker_pnl = difference(broker_pnl, flow)
        previous_nav = broker_equity
        if broker_row is None:
            report(day, "nav", "data", "missing_broker_nav")
        ledgers = {scope: book[0][day] for scope, book in books.items()}
        contracts = set().union(*ledgers.values(), {symbol for date, symbol in snapshots if date == day})
        if day not in snapshot_dates:
            report(day, "position", "data", "missing_broker_snapshot")
        for contract in sorted(contracts):
            quantities = [ledgers[scope][contract] for scope in ("strategy", "manual", "unattributed", "replay")]
            strategy, manual, unattributed, modeled = quantities
            account_qty = strategy + manual + unattributed
            broker = snapshots.get((day, contract))
            observed = decimal(broker["qty"]) if broker else 0 if day in snapshot_dates else None
            residual = difference(observed, account_qty)
            diff = difference(strategy, modeled) if comparable else None
            if residual:
                report(day, "position", "unexplained", "broker_position_residual", account_qty, observed)
            position_diff.append(dict(zip(POSITION_DIFF, (day, contract, *quantities, diff, account_qty, observed, residual))))

        gross, fees, strategy_pnl = books["strategy"][1][day]
        manual_pnl = books["manual"][1][day][2]
        unknown_pnl = books["unattributed"][1][day][2]
        ledger_replay = books["replay"][1][day][2]
        account_pnl = sum((strategy_pnl, manual_pnl, unknown_pnl)) if None not in (strategy_pnl, manual_pnl, unknown_pnl) else None
        if strategy_equity is not None:
            strategy_equity = strategy_equity + strategy_pnl if strategy_pnl is not None else None
        if expected_account_equity is not None:
            expected_account_equity = expected_account_equity + account_pnl + flow if None not in (account_pnl, flow) else None
        baseline = replay_daily.get(day)
        modeled_pnl = optional_number(baseline["net_pnl"]) if baseline else None
        modeled_equity = optional_number(baseline["equity"]) if baseline else None
        if replay_equity is not None:
            replay_equity = replay_equity + ledger_replay if ledger_replay is not None else None
        if baseline is None:
            report(day, "replay", "timing", "outside_replay_calendar")
        for code, expected, actual in (("replay_pnl_integrity", modeled_pnl, ledger_replay),
                                      ("replay_equity_integrity", modeled_equity, replay_equity),
                                      ("broker_pnl_residual", account_pnl, broker_pnl),
                                      ("broker_equity_residual", expected_account_equity, broker_equity)):
            residual = difference(actual, expected)
            if residual is not None and abs(residual) > CENT:
                report(day, "pnl", "data" if code.startswith("replay") else "unexplained", code, expected, actual)
        pnl_diff.append(dict(zip(PNL_DIFF, (day, gross, fees, strategy_pnl, strategy_equity, modeled_pnl, modeled_equity,
                                          difference(strategy_pnl, modeled_pnl) if comparable else None,
                                          difference(strategy_equity, modeled_equity) if comparable else None,
                                          manual_pnl, unknown_pnl, account_pnl, broker_equity, broker_pnl,
                                          difference(broker_pnl, account_pnl), difference(broker_equity, expected_account_equity)))))
    return deviations, position_diff, pnl_diff, exposure, summaries, comparable, fill_pricing


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("signals", "tickets", "fills", "orders", "positions", "nav",
                   "start-positions", "context", "replay", "marks", "out"):
        parser.add_argument("--" + option, required=True, type=Path)
    parser.add_argument("--position-dates", type=Path)
    parser.add_argument("--manual-map", type=Path)
    parser.add_argument("--trade-timezone", required=True)
    parser.add_argument("--version", choices=("main", "shadow", "diag_d1"), default="main")
    parser.add_argument("--currency", default="USD")
    parser.add_argument("--fee", type=decimal, default=Decimal("2"))
    parser.add_argument("--slippage-bps", type=decimal, default=Decimal(0))
    args = parser.parse_args(argv)
    if args.fee < 0 or args.slippage_bps < 0:
        parser.error("Expected fee and slippage must be nonnegative")
    try:
        deviations, positions, pnl, exposure, summaries, comparable, fill_pricing = run(args)
        args.out.mkdir(parents=True, exist_ok=True)
        for filename, columns, rows in (
            ("step_deviations.csv", DEVIATIONS, deviations), ("daily_position_diff.csv", POSITION_DIFF, positions),
            ("daily_pnl_diff.csv", PNL_DIFF, pnl), ("execution_exposure.csv", EXPOSURE, exposure),
            ("order_reconciliation.csv", ORDER_SUMMARY, summaries),
            ("fill_price_audit.csv", FILL_PRICING, sorted(fill_pricing, key=lambda row: (row["date"], row["exec_id"]))),
        ):
            write_csv(args.out / filename, columns, rows)
        counts = Counter((row["category"], row["code"]) for row in deviations)
        final = pnl[-1]
        def display(value):
            return f"{value:,.2f}" if value is not None else "unavailable"
        lines = [
            "# IBKR Paper reconciliation", "",
            f"Period {pnl[0]['date']} through {final['date']} · {args.version} · {args.currency}", "",
            f"Replay context {'matched' if comparable else 'mismatched'}.",
            f"Final strategy equity {display(final['strategy_equity'])}. "
            f"Replay equity {display(final['replay_equity'])}. Broker equity {display(final['broker_equity'])}.",
            f"Final strategy minus replay {display(final['equity_diff'])}. "
            f"Final broker equity residual {display(final['broker_equity_residual'])}.",
            f"Manual TEST execution fees and P&L are tracked separately across "
            f"{sum(row['scope'] == 'manual' for row in summaries)} order references.",
            "", "## Deviations", "",
        ]
        lines.extend(f"- {category} / {code} · {count}" for (category, code), count in sorted(counts.items()))
        if not counts:
            lines.append("No deviations.")
        bases = Counter(row["price_basis"] for row in fill_pricing)
        lines.extend(["", "## Fill price basis", "",
                      "See fill_price_audit.csv for each execution's price basis and per-contract notionals."])
        lines.extend(f"- {basis} · {count}" for basis, count in sorted(bases.items()))
        lines.extend(["", "## Exposure", "",
                      "Execution exposure rows show signed requested and filled quantities by dated leg, "
                      "with the residual measured against full execution. Daily position rows show resulting exposure.",
                      "Positions change on executions only. A rejected, cancelled or pending order leaves "
                      "existing positions in place until an execution changes them.",
                      "", "See the accompanying CSVs for order, position, exposure and P&L details.", ""])
        (args.out / "reconciliation_report.md").write_text("\n".join(lines), encoding="utf-8")
    except (ValueError, OSError, KeyError, ArithmeticError) as error:
        parser.exit(2, (str(error) if type(error) is ValueError else "Unable to reconcile supplied files") + "\n")


if __name__ == "__main__":
    main()
