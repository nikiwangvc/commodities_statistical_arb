"""Prepare paper snapshots and report daily broker-to-ledger reconciliation."""

import argparse
from collections import Counter
from datetime import timedelta
from decimal import Decimal
import csv
import json
from pathlib import Path

if __package__:
    from . import ibkr_mapping as mapping
    from .paper_auto_execution import BOOKS, now_et, settings
else:
    import ibkr_mapping as mapping
    from paper_auto_execution import BOOKS, now_et, settings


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
    lines.extend(f"- Position {row['LocalSymbol']} {row['Qty']}" for row in positions)
    lines.extend(f"- Net liquidation {row['NetLiquidation']} {row['Currency']}" for row in nav)
    lines.extend(["", "## Reconciliation residuals", ""])
    failed = not nav
    if (out / "flex_positions_raw.csv").exists() and nav:
        actual = {row["LocalSymbol"]: Decimal(row["Qty"]) for row in positions if Decimal(row["Qty"])}
        expected = expected_positions(batches)
        differences = {symbol: actual.get(symbol, 0) - expected.get(symbol, 0)
                       for symbol in sorted(actual.keys() | expected.keys())
                       if actual.get(symbol, 0) != expected.get(symbol, 0)}
        lines.append(f"- Broker minus ledger position lots: {differences or 'zero'}")
        failed |= bool(differences)
    else:
        lines.append("- Closing position or NAV evidence unavailable.")
    for ref, (_, order) in known.items():
        if order["date"] != run.name:
            continue
        residual = trade_counts.get(ref, 0) - order["filled"]
        lines.append(f"- {ref} execution lots minus cumulative order fills: {residual}")
        failed |= bool(residual)
    if unexplained:
        lines.append("- Unattributed executions: " + ", ".join(sorted(set(unexplained))))
        failed = True
    opening = rows(run / "ibkr_preclose" / "flex_nav_raw.csv")
    if opening and nav and opening[0]["Currency"] == nav[0]["Currency"]:
        nav_change = Decimal(nav[0]["NetLiquidation"]) - Decimal(opening[0]["NetLiquidation"])
        lines.append(f"- Net liquidation change since pre-close export: {nav_change} {nav[0]['Currency']}")
    audit = run / "ibkr_paper.jsonl"
    events = {"failure", "response_error", "broker_message", "position_residual", "entry_outcome"}
    entries = [json.loads(line) for line in audit.read_text(encoding="utf-8").splitlines()] if audit.exists() else []
    delayed_quotes = [entry for entry in entries if entry["event"] == "quote_type"
                      and entry.get("outcome") == "delayed quote used"]
    if delayed_quotes:
        lines.extend(["", "## Market data", ""])
        for entry in delayed_quotes:
            lines.append(f"- {entry['symbol']} · delayed quote used · IBKR type {entry['data_type']} · "
                         f"{entry['quote_timestamp']} ({entry['timestamp_source']})")
    lines.extend(["", "## Refusals and errors", ""])
    for entry in entries:
        if entry["event"] in events:
            value = entry.get("message") or entry.get("outcome") or str(entry)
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
    parser.add_argument("mode", choices=("snapshots", "report"))
    parser.add_argument("--phase-error")
    args = parser.parse_args()
    _, runs, _ = settings()
    run = runs / now_et().date().isoformat()
    ledger = runs.parent / "execution_ledger.json"
    batches = json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else []
    if args.mode == "snapshots":
        snapshots(run, batches)
        return 0
    return int(report(run, batches, args.phase_error))


if __name__ == "__main__":
    raise SystemExit(main())
