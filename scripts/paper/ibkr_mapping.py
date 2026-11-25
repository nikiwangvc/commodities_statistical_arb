"""Normalize local IBKR CSV/TSV exports without retaining account IDs."""

import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from zoneinfo import ZoneInfo

FILLS = "exec_id order_id order_ref trade_datetime_utc local_symbol expiry multiplier side qty price commission currency is_manual_test".split()
ORDERS = "order_id order_ref status why_held error_text submitted_datetime_utc".split()
POSITIONS = "as_of local_symbol qty avg_cost".split()
NAV = "date equity external_flow currency".split()
ACCOUNT_ID = re.compile(r"\b(?:DU|U|F|I)\d{5,}\b", re.I)


def key(value):
    return re.sub(r"[^a-z0-9]", "", value.lower())


def field(row, *aliases, default=""):
    return next((row[key(alias)] for alias in aliases if row.get(key(alias))), default)


def decimal(value):
    try:
        result = Decimal(str(value).replace(",", ""))
        if result.is_finite():
            return result
    except InvalidOperation:
        pass
    raise ValueError("Missing or invalid numeric field")


def signed_side(value):
    side = value.upper()
    if side in {"BUY", "BOT", "BOUGHT", "B"}:
        return "BUY"
    if side in {"SELL", "SLD", "SOLD", "S"}:
        return "SELL"
    raise ValueError("Missing or invalid execution side")


def parse_time(value):
    value = value.strip().replace(";", " ").replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        pass
    for pattern in ("%Y%m%d %H:%M:%S", "%Y%m%d %H%M%S", "%Y-%m-%d %H%M%S",
                    "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y"):
        try:
            return datetime.strptime(value, pattern)
        except ValueError:
            continue
    raise ValueError("Unsupported date/time format")


def utc(value, zone):
    moment = parse_time(value)
    if moment.tzinfo is None:
        if zone is None:
            raise ValueError("Naive timestamp requires --source-timezone")
        first = moment.replace(tzinfo=zone, fold=0)
        if first.utcoffset() != moment.replace(tzinfo=zone, fold=1).utcoffset():
            raise ValueError("Ambiguous or nonexistent local timestamp requires a UTC offset")
        moment = first
    return moment.astimezone(timezone.utc).isoformat()


def date(value):
    return parse_time(value).date().isoformat()


def write_csv(path, columns, rows):
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def broker_rows(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        first = stream.readline()
        stream.seek(0)
        header = None
        delimiter = max((",", "\t", ";"), key=first.count)
        for values in csv.reader(stream, delimiter=delimiter):
            if not values or not any(values):
                continue
            marker = values[0].strip().upper()
            if marker in {"BOS", "EOS", "BOF", "EOF"}:
                header = None
                continue
            if marker in {"HEADER", "HDR"}:
                header = [key(value) for value in values[1:]]
                continue
            if marker in {"DATA", "ROW"}:
                values = values[1:]
            if header is None:
                header = [key(value) for value in values]
                continue
            if len(header) != len(values):
                raise ValueError("Broker row has a different column count than its header")
            yield dict(zip(header, map(str.strip, values)))


def contract(row, lookup):
    explicit = field(row, "LocalSymbol", "Local Symbol")
    symbol = field(row, "Symbol")
    expiry = field(row, "Expiry", "Expiration", "LastTradingDay")
    mapped = lookup.get(field(row, "Conid", "Contract ID")) or lookup.get((symbol, expiry))
    if explicit:
        return explicit
    if mapped:
        return mapped
    if re.fullmatch(r"\S+[FGHJKMNQUVXZ]\d{1,4}", symbol):
        return symbol
    raise ValueError("Dated local symbol unavailable; supply a contract map")


def normalize(kind, path, *, zone=None, lookup=None, as_of="", commission_sign=None, default_currency=""):
    raw = list(broker_rows(path))
    account_columns = {"account", "accountid", "accountnumber", "clientaccountid", "acctnumber", "accountalias", "acctid"}
    accounts = sorted({value for row in raw for name, value in row.items()
                       if name in account_columns and value}, key=len, reverse=True)
    identifiers = {field(row, "Account", "Account ID", "Account Number", "ClientAccountID", "AcctNumber", "AcctId")
                   for row in raw} - {""}
    if len(identifiers) > 1:
        raise ValueError("Use one broker account per input file")
    lookup = lookup or {}

    def redact(value):
        for account in accounts:
            value = re.sub(r"(?<!\w)" + re.escape(account) + r"(?!\w)", "[redacted]", value, flags=re.I)
        return ACCOUNT_ID.sub("[redacted]", value)

    results = []
    for row in raw:
        ref = field(row, "OrderReference", "Order Ref", "OrderRef")
        order_id = field(row, "IBOrderID", "OrderID", "Brokerage Order ID")
        currency = field(row, "CurrencyPrimary", "Currency", "Base Currency", "FunctionalCurrency",
                         default=default_currency).upper()
        if kind in {"flex", "tws"}:
            detail = field(row, "LevelOfDetail").upper()
            if detail and detail not in {"EXECUTION", "EXECUTIONS"}:
                continue
            transaction = field(row, "TransactionType").upper()
            if "CANCEL" in transaction or "CORRECT" in transaction:
                raise ValueError("Resolve canceled or corrected executions before normalization")
            exec_id = field(row, "IBExecID", "IB Execution ID", "ExecID", "Execution ID", "ID")
            if not exec_id:
                raise ValueError("Execution ID is required; export execution-level detail")
            day = field(row, "TradeDate", "Date")
            timestamp = field(row, "DateTime", "Execution DateTime", "Trade Date Time")
            if not timestamp:
                clock = field(row, "TradeTime", "Time", "Execution Time")
                if not day or not clock:
                    raise ValueError("Execution date and time are required")
                timestamp = f"{day} {clock}"
            commission = field(row, "IBCommission", "Commission", "Commissions", "Comm")
            fee_currency = field(row, "IBCommissionCurrency", "Commission Currency").upper()
            if fee_currency and fee_currency != currency:
                raise ValueError("Commission and contract currencies differ")
            local_symbol = contract(row, lookup)
            qty = abs(decimal(field(row, "Quantity", "Qty", "Shares", "Size")))
            multiplier = decimal(field(row, "Multiplier", "Mult", default=lookup.get(("multiplier", local_symbol), "")))
            if qty <= 0 or multiplier <= 0:
                raise ValueError("Execution quantity and multiplier must be positive")
            sign = commission_sign or ("cash-flow" if kind == "flex" else "cost")
            cost = decimal(commission) * (-1 if sign == "cash-flow" else 1) if commission else ""
            result = dict(exec_id=exec_id, order_id=order_id, order_ref=ref,
                          trade_datetime_utc=utc(timestamp, zone), local_symbol=local_symbol,
                          expiry=field(row, "Expiry", "Expiration", "LastTradingDay"),
                          multiplier=multiplier, side=signed_side(field(row, "Buy/Sell", "Action", "Side")),
                          qty=qty, price=decimal(field(row, "TradePrice", "Price", "Fill Price")),
                          commission=cost, currency=currency)
        elif kind == "orders":
            submitted = field(row, "OrderPlacementTime", "OrderTime", "Submitted DateTime")
            result = dict(order_id=order_id, order_ref=ref, status=field(row, "Status", "OrderStatus"),
                          why_held=field(row, "WhyHeld"), error_text=field(row, "ErrorText", "ErrorMessage"),
                          submitted_datetime_utc=utc(submitted, zone) if submitted else "")
        elif kind == "positions":
            detail = field(row, "LevelOfDetail").upper()
            if detail and detail != "SUMMARY":
                continue
            amount = decimal(field(row, "Position", "Quantity", "Qty"))
            if field(row, "Side", "Long/Short").upper() in {"SHORT", "SELL"}:
                amount = -abs(amount)
            cost = field(row, "CostBasisPrice", "Average Cost", "Avg Cost")
            result = dict(as_of=date(field(row, "ReportDate", "As Of", "Date", default=as_of)),
                          local_symbol=contract(row, lookup), qty=amount, avg_cost=decimal(cost) if cost else "")
        else:
            flows = ("DepositsWithdrawals", "Internal Cash Transfers", "IncomingOutgoingTransfers")
            from_day = field(row, "FromDate")
            to_day = date(field(row, "ToDate", "ReportDate", "Date", default=as_of))
            if from_day and date(from_day) != to_day:
                raise ValueError("Change in NAV must be exported one day at a time")
            result = dict(date=to_day,
                          equity=decimal(field(row, "EndingValue", "Ending NAV", "End NAV", "Equity", "Net Liquidation")),
                          external_flow=sum(decimal(field(row, column, default="0")) for column in flows),
                          currency=currency)
        result = {name: redact(value) if isinstance(value, str) else value for name, value in result.items()}
        if kind in {"flex", "tws"}:
            result["is_manual_test"] = str(result["order_ref"].startswith("TEST-")).lower()
        results.append(result)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("flex", "tws", "orders", "positions", "nav"))
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source-timezone")
    parser.add_argument("--as-of")
    parser.add_argument("--contract-map", type=Path)
    parser.add_argument("--commission-sign", choices=("cash-flow", "cost"))
    parser.add_argument("--default-currency", default="")
    args = parser.parse_args()
    lookup = {}
    try:
        if args.contract_map:
            with args.contract_map.open(encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    if row.get("conid"):
                        lookup[row["conid"]] = row["local_symbol"]
                    if row.get("symbol") and row.get("expiry"):
                        lookup[(row["symbol"], row["expiry"])] = row["local_symbol"]
                    if row.get("multiplier"):
                        lookup[("multiplier", row["local_symbol"])] = row["multiplier"]
        rows = normalize(args.kind, args.input, zone=ZoneInfo(args.source_timezone) if args.source_timezone else None,
                         lookup=lookup, as_of=args.as_of or "", commission_sign=args.commission_sign,
                         default_currency=args.default_currency)
        columns = {"flex": FILLS, "tws": FILLS, "orders": ORDERS, "positions": POSITIONS, "nav": NAV}
        write_csv(args.output, columns[args.kind], rows)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(2, (str(error) if type(error) is ValueError else "Unable to read mapping inputs or write output") + "\n")


if __name__ == "__main__":
    main()
