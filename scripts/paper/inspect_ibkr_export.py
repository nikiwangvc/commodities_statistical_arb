"""Summarize IBKR export columns and price units without printing row data."""

import argparse
from collections import Counter
import csv
from pathlib import Path
import re

if __package__:
    from .ibkr_mapping import ACCOUNT_COLUMNS, ACCOUNT_ID, broker_rows, contract, date, decimal, field, key, normalize_price, read_closes
else:
    from ibkr_mapping import ACCOUNT_COLUMNS, ACCOUNT_ID, broker_rows, contract, date, decimal, field, key, normalize_price, read_closes


def inspect(path, closes):
    headers = []
    rows = list(broker_rows(path, on_header=lambda header: headers.append(tuple(header))))
    accounts = {key(value) for row in rows
                for name, value in row.items() if name in ACCOUNT_COLUMNS and value}
    units = Counter()
    for row in rows:
        value = field(row, "TradePrice", "Price", "Fill Price")
        if not value:
            continue
        try:
            exported_symbol = field(row, "Local Symbol", "Symbol").upper()
            if re.fullmatch(r"MES(?:\s*[FGHJKMNQUVXZ]\d{1,4})?", exported_symbol):
                units["index points"] += 1
                continue
            symbol = contract(row, {})
            multiplier = decimal(field(row, "Multiplier", "Mult"))
            timestamp = field(row, "TradeDate", "Date", "DateTime", "Execution DateTime", "Trade Date Time")
            close = closes.get((date(timestamp), symbol)) if timestamp and closes else None
            pricing = normalize_price(symbol, decimal(value), multiplier, close,
                                      manual=field(row, "OrderReference", "Order Ref").startswith("TEST-"))
            if pricing["price_basis"] in {"native", "manual_native"}:
                unit = "native quote (unit unspecified)"
            elif symbol.upper().startswith("CSC"):
                unit = "USD/lb"
            elif pricing["price_basis"] == "unmagnified_quote":
                unit = "USD/bu" if symbol.upper().startswith("ZO") else "USD/lb"
            else:
                unit = "cents/bu" if symbol.upper().startswith("ZO") else "cents/lb"
            units[unit] += 1
        except ValueError:
            units["undetermined (check contract, reference close and multiplier)"] += 1
    for header in dict.fromkeys(headers):
        safe_names = ["[redacted]" if any(account and account in key(name) for account in accounts)
                      else ACCOUNT_ID.sub("[redacted]", name) for name in header]
        print("Columns:", ", ".join(safe_names))
    print(f"Data rows: {len(rows)}")
    print(f"Rows with a trade price: {sum(units.values())}")
    for unit, count in sorted(units.items()):
        print(f"Trade price units: {unit} ({count} rows)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--marks", type=Path)
    args = parser.parse_args()
    try:
        inspect(args.input, read_closes(args.marks) if args.marks else {})
    except (ValueError, OSError, csv.Error):
        parser.exit(2, "Unable to read export or reference marks. Check CSV headers and row widths.\n")


if __name__ == "__main__":
    main()
