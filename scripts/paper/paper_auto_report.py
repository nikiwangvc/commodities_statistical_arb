"""Prepare paper snapshots and report daily broker-to-ledger reconciliation."""

import argparse
from collections import Counter
from datetime import timedelta
from decimal import Decimal
import csv
import json
from pathlib import Path

if __package__:
    from . import ibkr_mapping as mapping, paper_ledger_pnl
    from .ib_paper_client import COMPETING_SESSION
    from .paper_auto_execution import BOOKS, atomic_json, now_et, recover_rejected_orders, settings
else:
    import ibkr_mapping as mapping
    import paper_ledger_pnl
    from ib_paper_client import COMPETING_SESSION
    from paper_auto_execution import BOOKS, atomic_json, now_et, recover_rejected_orders, settings


def seed_ledger(runs):
    """Import only the verified November 2026 Amendment 1 D1 entry."""
    if __package__:
        from . import ib_paper_trader as trader
    else:
        import ib_paper_trader as trader

    ledger = runs.parent / "execution_ledger.json"
    entry, close = "2026-11-25", "2026-11-30"
    original = runs / entry / "ibkr"
    closing = runs / close / "diag_d1" / "ibkr"
    manual = mapping.read_manual_map(original / "manual_order_map.csv")
    tickets = rows(runs / entry / "diag_d1" / "order_ticket.csv")
    expected = {"DIAG-20261125-CBCSC-A-CBF7": ("CBF7", "BUY", 1),
                "DIAG-20261125-CBCSC-B-CSCF7": ("CSCF7", "SELL", 2)}
    if len(tickets) != 2 or {row["ticket_id"] for row in tickets} != expected.keys():
        raise ValueError("Expected the two original Amendment 1 D1 tickets")
    if manual.get(("perm_id", "697772767")) != "DIAG-20261125-CBCSC-A-CBF7":
        raise ValueError("Expected the Amendment 1 CB permanent ID in the manual map")
    sources = [(close, row) for row in rows(closing / "ib_api_executions.csv")]
    sources += [(entry, row) for row in rows(original / "manual_executions_from_mobile.csv")]
    executions = {}
    seen = set()
    for day, fill in sources:
        ref = mapping.manual_ref(fill["OrderRef"], fill["OrderID"], fill["PermID"], manual)
        mapped = mapping.manual_ref("", fill["OrderID"], fill["PermID"], manual)
        if (ref not in expected or mapped != ref or not fill["ExecID"] or fill["ExecID"] in seen
                or fill["DateTime"][:10] != day or (day == close) != (fill["PermID"] == "697772767")):
            raise ValueError("Unmapped, duplicate or unexpected Amendment 1 execution")
        seen.add(fill["ExecID"])
        executions.setdefault(ref, []).append(fill)
    legs = []
    for ticket in tickets:
        ticket = trader.checked_ticket(ticket)
        ref = ticket["ticket_id"]
        symbol, side, qty = expected[ref]
        fills = executions.get(ref, [])
        if ((ticket["local_symbol"], ticket["side"], ticket["qty"], ticket["run_date"],
             ticket["version"], ticket["reason"]) != (symbol, side, qty, entry, "diag_d1", "entry")
                or len(fills) != qty
                or any((fill["LocalSymbol"], mapping.signed_side(fill["Side"]), Decimal(fill["Quantity"]))
                       != (symbol, side, 1) for fill in fills)):
            raise ValueError(f"{ref}: historical fills disagree with the ticket")
        ticket = {key: str(value) if isinstance(value, Decimal) else value for key, value in ticket.items()}
        legs.append(dict(ticket=ticket, orders=[dict(
            ref=ref, stage=1, date=entry, qty=qty, side=side, filled=qty, terminal=True,
            legacy_filled=True, perm_id=fills[0]["PermID"], fills=fills,
        )]))
    batches = [dict(book="diag_d1", entry=True, date=entry, done=True, legs=legs)]
    positions = {}
    for row in rows(closing / "flex_positions_raw.csv"):
        if row["AsOf"] != close or row["LocalSymbol"] in positions:
            raise ValueError("Closing position snapshot has a wrong date or duplicate symbol")
        positions[row["LocalSymbol"]] = Decimal(row["Qty"])
    if positions != expected_positions(batches):
        raise ValueError(f"Amendment 1 fills disagree with the closing IBKR positions: {positions}")
    with trader.mutation_lock(ledger.parent, True):
        if ledger.exists() or any(runs.glob("*/auto_order_tickets.csv")):
            raise ValueError("Ledger or automated ticket history already exists")
        atomic_json(ledger, batches)
    return ledger


ADOPTABLE_REASONS = {"exit", "stop", "time_exit"}


def adopt_manual(run, batches_path):
    """Register today's D1 exit tickets that were entered by hand in TWS.

    The orders must carry the ticket IDs as their Order Ref and be LMT DAY
    with the ticket quantity. The ledger then tracks them exactly like an
    automated stage-1 submission: the next broker refresh reads their status
    and executions by Order Ref, and any mismatch stops the automation.
    """
    if __package__:
        from . import ib_paper_trader as trader
    else:
        import ib_paper_trader as trader

    day = run.name
    path = run / "diag_d1" / "order_ticket.csv"
    tickets = [trader.checked_ticket(row) for row in rows(path)]
    if {ticket["leg"] for ticket in tickets} != {"a", "b"} or len(tickets) != 2:
        raise ValueError("Adoption requires both D1 spread-leg tickets")
    if any(ticket["run_date"] != day or ticket["version"] != "diag_d1" or ticket["pair"] != "CBCSC"
           or ticket["reason"] not in ADOPTABLE_REASONS for ticket in tickets):
        raise ValueError("Adoption is limited to today's D1 CB/CSC exit tickets")
    with trader.mutation_lock(batches_path.parent, True):
        batches = json.loads(batches_path.read_text(encoding="utf-8")) if batches_path.exists() else []
        if any(not batch["done"] for batch in batches):
            raise ValueError("An outstanding ledger batch already exists")
        known = {order["ref"] for _, order in ledger_orders(batches)}
        if any(ticket["ticket_id"] in known for ticket in tickets):
            raise ValueError("Today's D1 tickets are already in the ledger")
        held = expected_positions(batches, "diag_d1")
        if any(held.get(ticket["local_symbol"], 0) != -trader.signed(ticket["side"], ticket["qty"])
               for ticket in tickets) or len(held) != 2:
            raise ValueError(f"Tickets do not flatten the ledger D1 position {dict(held)}")
        if expected_positions(batches, "main"):
            raise ValueError("The main book holds a position")
        legs = []
        for ticket in tickets:
            stored = {key: str(value) if isinstance(value, Decimal) else value for key, value in ticket.items()}
            legs.append(dict(ticket=stored, orders=[dict(
                ref=ticket["ticket_id"], stage=1, date=day, qty=ticket["qty"], side=ticket["side"],
                filled=0, terminal=False, manual=True,
            )]))
        batches.append(dict(book="diag_d1", entry=False, date=day, done=False, legs=legs))
        atomic_json(batches_path, batches)
    return [ticket["ticket_id"] for ticket in tickets]


def rows(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def ledger_orders(batches, book=None, cutoff=None):
    for batch in batches:
        if book and batch["book"] != book:
            continue
        for leg in batch["legs"]:
            for order in leg["orders"]:
                if not cutoff or order["date"] <= cutoff:
                    yield leg["ticket"]["local_symbol"], order


def expected_positions(batches, book=None, cutoff=None):
    result = Counter()
    for symbol, order in ledger_orders(batches, book, cutoff):
        result[symbol] += order["filled"] * (1 if order["side"] == "BUY" else -1)
    return Counter({symbol: qty for symbol, qty in result.items() if qty})


def snapshots(run, batches):
    recover_rejected_orders(batches, run.parent)
    day = run.name
    if any(order["date"] == day for _, order in ledger_orders(batches)):
        raise ValueError("Orders already exist for this run; preserve the original signal inputs")
    for book in BOOKS:
        folder = run / book
        folder.mkdir(exist_ok=True)
        existing = rows(folder / "positions_input.csv")
        held = expected_positions(batches, book)
        if existing and {row["local_symbol"]: Decimal(row["qty"]) for row in existing if Decimal(row["qty"])} != held:
            raise ValueError("Existing book snapshot differs from the execution ledger")
        mapping.write_csv(folder / "positions_input.csv", mapping.POSITIONS,
                          (dict(as_of=day, local_symbol=symbol, qty=qty, avg_cost="")
                           for symbol, qty in sorted(held.items())))
        pending = []
        for batch in batches:
            if batch["done"] or batch["book"] != book:
                continue
            for leg in batch["legs"]:
                ticket = leg["ticket"]
                pending.append(dict(ticket_id=ticket["ticket_id"], side=ticket["side"],
                                    qty=ticket["qty"], status="AwaitingAmendment2"))
        mapping.write_csv(folder / "pending_orders.csv", ("ticket_id", "side", "qty", "status"), pending)


def report(run, batches, phase_error=None):
    recover_rejected_orders(batches, run.parent)
    lines = [f"# Daily paper summary {run.name}", ""]
    if phase_error:
        lines.extend([f"Phase error: {phase_error}", ""])
    for book in ("main", "shadow", "diag_d1"):
        lines.extend([f"## {book}", ""])
        signals = rows(run / book / "catchup_signal_log.csv") + rows(run / book / "signal_log.csv")
        for signal in signals:
            lines.append(f"- Bar {signal['bar_date'] or 'none'} · {signal['action']} · "
                         f"{signal['block_reason'] or 'no block'} · z {signal['z'] or 'unavailable'}")
        if not signals:
            lines.append("- Signal evidence unavailable.")
        lines.append("")
    out = run / "ibkr"
    orders = rows(out / "broker_orders_raw.csv")
    fills = rows(out / "ib_api_executions.csv")
    positions = rows(out / "flex_positions_raw.csv")
    nav = rows(out / "flex_nav_raw.csv")
    lines.extend(["## Broker evidence", ""])
    known = {row["ref"]: (symbol, row) for symbol, row in ledger_orders(batches)}
    for order in orders:
        if order["OrderRef"] in known or order["Status"] not in {"Filled", "Cancelled", "ApiCancelled"}:
            tracked = known.get(order["OrderRef"])
            filled = tracked[1]["filled"] if tracked else order["Filled"]
            lines.append(f"- Order {order['OrderRef'] or 'unattributed'} · {order['LocalSymbol']} "
                         f"{order['Action']} {order['Quantity']} · {order['Status']} · "
                         f"filled {filled} · remaining {order['Remaining'] or 'unavailable'}")
    if not orders:
        lines.append("- No orders in the export.")
    for ref, (symbol, order) in known.items():
        if order.get("rejected") and order["date"] == run.name:
            placement = " · excluded from placement count" if order.get("pricing_rejected") else ""
            lines.append(f"- Order {ref} · {symbol} · rejected · filled 0{placement} · {order['error']}")
    trade_counts = Counter()
    seen = set()
    unexplained = []
    for fill in fills:
        if fill["ExecID"] in seen:
            continue
        seen.add(fill["ExecID"])
        # IB executions are UTC. The regular dairy session is within the same UTC date.
        if fill["DateTime"][:10] != run.name:
            continue
        ref = fill["OrderRef"] or "unattributed"
        trade_counts[ref] += Decimal(fill["Quantity"])
        lines.append(f"- Fill {ref} · {fill['LocalSymbol']} {fill['Side']} "
                     f"{fill['Quantity']} at {fill['TradePrice']} · commission {fill['Commission'] or 'unavailable'}")
        if ref not in known:
            unexplained.append(ref)
    if not trade_counts:
        lines.append("- No executions dated today.")
    lines.extend(f"- Position {row['LocalSymbol']} {row['Qty']} · IBKR raw average cost "
                 f"{row.get('AvgCost') or 'unavailable'}" for row in positions)
    lines.extend(f"- NAV snapshot {row['NetLiquidation']} {row['Currency']} · "
                 f"received {row.get('Timestamp', 'unavailable')}" for row in nav)
    if not nav:
        lines.append("- NAV snapshot unavailable.")
    pnl_lines, pnl_residuals = paper_ledger_pnl.describe(run, batches, rows, nav)
    lines.extend(pnl_lines)
    lines.extend(["", "## Reconciliation residuals", ""])
    lines.extend(pnl_residuals)
    failed = not nav or nav[0]["NetLiquidation"] == "unavailable"
    if (out / "flex_positions_raw.csv").exists():
        actual = {row["LocalSymbol"]: Decimal(row["Qty"]) for row in positions if Decimal(row["Qty"])}
        expected = expected_positions(batches)
        differences = {symbol: actual.get(symbol, 0) - expected.get(symbol, 0)
                       for symbol in sorted(actual.keys() | expected.keys())
                       if actual.get(symbol, 0) != expected.get(symbol, 0)}
        lines.append(f"- Broker minus ledger position lots: {differences or 'zero'}")
        failed |= bool(differences)
    else:
        lines.append("- Closing position evidence unavailable.")
        failed = True
    for ref, (_, order) in known.items():
        if order["date"] != run.name:
            continue
        residual = trade_counts.get(ref, 0) - order["filled"]
        lines.append(f"- {ref} execution lots minus cumulative order fills: {residual}")
        failed |= bool(residual)
    if unexplained:
        lines.append("- Unattributed executions: " + ", ".join(sorted(set(unexplained))))
        failed = True
    audit = run / "ibkr_paper.jsonl"
    events = {"failure", "response_error", "broker_message", "market_data_refusal", "position_residual", "entry_outcome"}
    entries = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()] if audit.exists() else []
    delayed_quotes = [entry for entry in entries if entry["event"] == "quote_type"
                      and entry.get("outcome") == "delayed quote used"]
    fallbacks = [entry for entry in entries if entry["event"] == "quote fallback"]
    if delayed_quotes or fallbacks:
        lines.extend(["", "## Market data", ""])
        for entry in delayed_quotes:
            lines.append(f"- {entry['symbol']} · delayed quote used · IBKR type {entry['data_type']} · "
                         f"{entry['quote_timestamp']} ({entry['timestamp_source']})")
        for entry in fallbacks:
            lines.append(f"- {entry['ref']} · quote fallback · {entry['source']} "
                         f"· {entry['quote_date']} · limit {entry['limit']}")
    lines.extend(["", "## Refusals and errors", ""])
    for entry in entries:
        if entry["event"] in events:
            value = entry.get("message") or entry.get("outcome") or str(entry)
            if entry.get("code") == 10197:
                value = COMPETING_SESSION
            lines.append(f"- {entry['time']} · {entry['event']} · {value}")
    if not any(entry["event"] in events for entry in entries):
        lines.append("- No broker refusals or errors recorded.")
    for phase in ("premarket", "preclose", "postclose"):
        if (run / f"{phase}.log").exists():
            lines.append(f"- [{phase} log]({phase}.log)")
    (run / "daily_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("snapshots", "report", "seed-ledger", "adopt-manual"))
    parser.add_argument("--phase-error")
    args = parser.parse_args()
    _, runs, _ = settings()
    if args.mode == "seed-ledger":
        print(f"Seeded the Amendment 1 D1 entry in {seed_ledger(runs)}")
        return 0
    run = runs / now_et().date().isoformat()
    ledger = runs.parent / "execution_ledger.json"
    if args.mode == "adopt-manual":
        refs = adopt_manual(run, ledger)
        print(f"Adopted manual D1 orders {', '.join(refs)} into {ledger}")
        return 0
    batches = json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else []
    if args.mode == "snapshots":
        snapshots(run, batches)
        return 0
    return int(report(run, batches, args.phase_error))


if __name__ == "__main__":
    raise SystemExit(main())
