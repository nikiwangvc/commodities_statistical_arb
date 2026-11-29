"""Identifiers for the D1 Amendment 1 paper flatten."""

import argparse
import csv
from decimal import Decimal
import json
from pathlib import Path


CB_REF = "DIAG-20261125-CBCSC-A-CBF7"
CB_PERM_ID = 697772767
FLAT_REF = "DIAG-20261125-CBCSC-FLAT-CSCF7"
FLAT_TICKET = "flatten_ticket.csv"
FLAT_QTY = 2
FLAT_SYMBOL = "CSCF7"

RUN_DATE = "2026-11-30"


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def reconcile(run_dir):
    """Match Monday's Amendment 1 records to the exported paper position."""
    broker = run_dir / "ibkr"
    if read_rows(broker / "position_dates.csv") != [{"date": RUN_DATE}]:
        raise ValueError("Expected the November 30 broker position export")
    positions = {row["LocalSymbol"]: Decimal(row["Qty"])
                 for row in read_rows(broker / "flex_positions_raw.csv")}
    by_ref = {CB_REF: [], FLAT_REF: []}
    seen = set()
    for fill in read_rows(broker / "ib_api_executions.csv"):
        ref = CB_REF if fill["PermID"] == str(CB_PERM_ID) else fill["OrderRef"]
        if ref not in by_ref:
            continue
        if fill["ExecID"] in seen or not fill["ExecID"]:
            raise ValueError("Missing or duplicate execution ID")
        seen.add(fill["ExecID"])
        symbol = "CBF7" if ref == CB_REF else FLAT_SYMBOL
        quantity = Decimal(fill["Quantity"])
        if fill["LocalSymbol"] != symbol or fill["Side"] not in {"BOT", "BUY"} or quantity <= 0:
            raise ValueError(f"Execution contradicts {ref}")
        by_ref[ref].append(fill)
    cb_fills, flat_fills = by_ref[CB_REF], by_ref[FLAT_REF]
    cb = sum(Decimal(row["Quantity"]) for row in cb_fills)
    flat = sum(Decimal(row["Quantity"]) for row in flat_fills)
    orders = read_rows(broker / "broker_orders_raw.csv")
    cb_orders = [row for row in orders if row["PermID"] == str(CB_PERM_ID)]
    flat_orders = [row for row in orders if row["OrderRef"] == FLAT_REF]
    actual = {symbol: positions.get(symbol, Decimal(0)) for symbol in ("CBF7", FLAT_SYMBOL)}
    expected = {"CBF7": cb, FLAT_SYMBOL: flat - FLAT_QTY}
    issues = []
    if actual != expected:
        issues.append("Execution quantities and broker positions disagree")
    if cb not in {0, 1} or flat not in {0, 1, 2} or (cb and flat):
        issues.append("Execution quantities require Pu's review")
    for ref, rows, filled in ((CB_REF, cb_orders, cb), (FLAT_REF, flat_orders, flat)):
        if any(row["Status"] == "Filled" and filled == 0
               or row["Filled"] and Decimal(row["Filled"]) != filled for row in rows):
            issues.append(f"Order status and executions disagree for {ref}")
    if flat:
        canceled = {"Cancelled", "ApiCancelled"}
        audit = run_dir / "ibkr_paper.jsonl"
        broker_cancel = any(row["Status"] in canceled for row in cb_orders)
        audit_cancel = audit.exists() and any(
            row.get("event") == "cancel_result" and row.get("PermID") == CB_PERM_ID
            and row.get("Status") in canceled
            for line in audit.read_text(encoding="utf-8").splitlines() if (row := json.loads(line))
        )
        if not (audit_cancel or broker_cancel) or any(row["Status"] not in canceled for row in cb_orders):
            issues.append("CB cancellation could not be reconciled")
    if flat and not (run_dir / FLAT_TICKET).exists():
        issues.append("FLAT execution has no local flatten ticket")
    elif flat:
        ticket, = read_rows(run_dir / FLAT_TICKET)
        if any(Decimal(row["TradePrice"]) > Decimal(ticket["limit_price"]) for row in flat_fills):
            issues.append("FLAT execution exceeded the recorded limit")
    if issues:
        outcome = "review required"
    elif flat == FLAT_QTY:
        outcome = "spread position not established due to CB liquidity"
    elif cb == 1:
        outcome = "D1 spread established"
    else:
        outcome = "D1 still has CSC exposure"
    return dict(run_date=RUN_DATE, outcome=outcome, issues=issues, expected=expected, actual=actual,
                cb_order_statuses=[row["Status"] for row in cb_orders],
                flat_order_statuses=[row["Status"] for row in flat_orders],
                cb_fills=cb_fills, flat_fills=flat_fills)


def main():
    parser = argparse.ArgumentParser(description="Reconcile the November 30 D1 broker export offline.")
    parser.add_argument("--run-dir", type=Path, required=True)
    args = parser.parse_args()
    report = reconcile(args.run_dir)
    output = args.run_dir / "amendment_1_reconciliation.json"
    output.write_text(json.dumps(report, default=str, indent=2) + "\n", encoding="utf-8")
    print(f"{report['outcome']}. {output}")
    return 2 if report["issues"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
