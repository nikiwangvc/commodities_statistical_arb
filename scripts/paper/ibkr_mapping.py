"""Normalize local IBKR CSV/TSV exports without retaining account IDs."""

import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from zoneinfo import ZoneInfo

BASE_FILLS = "exec_id order_id order_ref trade_datetime_utc local_symbol expiry multiplier side qty price commission currency is_manual_test".split()
PRICE_AUDIT = "price_basis ibkr_price ibkr_multiplier price_magnifier ibkr_notional notional".split()
FILLS = BASE_FILLS + PRICE_AUDIT
ORDERS = "order_id order_ref status why_held error_text submitted_datetime_utc".split()
POSITIONS = "as_of local_symbol qty avg_cost".split()
NAV = "date equity external_flow currency".split()
ACCOUNT_ID = re.compile(r"\b(?:DU|U|F|I)\d{5,}\b", re.I)
ACCOUNT_COLUMNS = {"account", "accountid", "accountnumber", "clientaccountid", "acctnumber", "accountalias", "acctid"}
QUOTE_UNITS = {"CB": (200, 100), "ZO": (50, 100), "CSC": (20000, 1)}
CENT = Decimal("0.01")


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


def read_manual_map(path):
    ids = {}
    if path is None:
        return ids
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        columns = set(reader.fieldnames or ())
        if "ticket_id" not in columns or not columns & {"ib_order_id", "perm_id"}:
            raise ValueError("Manual map requires ticket_id and ib_order_id or perm_id")
        for row in reader:
            ref = (row["ticket_id"] or "").strip()
            entries = [(name, (row.get(name) or "").strip()) for name in ("ib_order_id", "perm_id")]
            if not ref or ref.upper().startswith("TEST-") or ref.endswith("-R1") or not any(v for _, v in entries):
                raise ValueError("Invalid manual order map row")
            for name, value in entries:
                numeric_id = re.fullmatch(r"-?[1-9]\d*", value)
                mobile_order_id = name == "ib_order_id" and re.fullmatch(
                    r"[0-9a-fA-F]{8}(?:\.[0-9a-fA-F]{8}){2}\.[0-9a-fA-F]{4}", value
                )
                if value and (not (numeric_id or mobile_order_id) or ids.setdefault((name, value), ref) != ref):
                    raise ValueError("Invalid or conflicting manual order identifier")
    return ids


def manual_ref(ref, order_id, perm_id, manual):
    matches = {manual.get(("ib_order_id", str(order_id))), manual.get(("perm_id", str(perm_id)))} - {None}
    if len(matches) > 1 or (matches and ref and ref not in matches):
        raise ValueError("Manual order map conflicts with broker identity")
    return ref or next(iter(matches), "")


def broker_rows(path, *, on_header=None):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        first = stream.readline()
        stream.seek(0)
        header = None
        sections = {}
        delimiter = max((",", "\t", ";"), key=first.count)
        for values in csv.reader(stream, delimiter=delimiter):
            if not values or not any(values):
                continue
            marker = values[0].strip().upper()
            if marker in {"BOS", "EOS", "BOF", "EOF"}:
                header = None
                sections.clear()
                continue
            section_marker = values[1].strip().upper() if len(values) > 1 else ""
            if section_marker in {"HEADER", "HDR"} and marker not in {"HEADER", "HDR", "DATA", "ROW"}:
                sections[marker] = [key(value) for value in values[2:]]
                if on_header:
                    on_header(values[2:])
                continue
            if marker in sections:
                if section_marker not in {"DATA", "ROW"}:
                    continue
                header, values = sections[marker], values[2:]
            if marker in {"HEADER", "HDR"}:
                header = [key(value) for value in values[1:]]
                if on_header:
                    on_header(values[1:])
                continue
            if marker in {"DATA", "ROW"}:
                values = values[1:]
            if header is None:
                header = [key(value) for value in values]
                if on_header:
                    on_header(values)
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


def read_closes(path):
    closes = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"date", "local_symbol", "close"} <= set(reader.fieldnames or ()):
            raise ValueError("Marks require date, local_symbol and close columns")
        for row in reader:
            identity = row["date"], row["local_symbol"]
            close = decimal(row["close"])
            if closes.setdefault(identity, close) != close:
                raise ValueError("Conflicting reference closes for a dated contract")
    return closes


def normalize_price(symbol, price, multiplier, close, override="", *, manual=False):
    match = re.fullmatch(r"(CB|CSC|ZO)[FGHJKMNQUVXZ]\d{1,4}", symbol.upper())
    point_value, magnifier = QUOTE_UNITS[match[1]] if match else (multiplier, 1)
    divisor = Decimal(1)
    normalized_price = price
    basis = "native"
    if not match:
        basis = "manual_native" if manual else "native"
    else:
        magnifier = decimal(override) if override else Decimal(magnifier)
        if magnifier < 1:
            raise ValueError("price_magnifier must be at least 1")
        if price <= 0:
            raise ValueError("TradePrice must be positive for CB, CSC and ZO")
        if magnifier == 1:
            basis = "strategy_quote"
            if multiplier != point_value:
                raise ValueError("Multiplier is inconsistent with the strategy point value and notional")
            if close and close > 0 and not close / 2 <= price <= close * 2:
                raise ValueError("TradePrice magnitude is inconsistent with the reference close")
        else:
            if multiplier not in (point_value, point_value * magnifier):
                raise ValueError("Multiplier matches neither strategy point value nor magnified contract size")
            if close is None or close <= 0:
                raise ValueError("Ambiguous TradePrice basis; supply a positive same-date reference close via --marks")
            # Both a twofold price move and an overlapping range need explicit review.
            candidates = [scale for scale in (Decimal(1), magnifier)
                          if close / 2 <= price * scale <= close * 2
                          and (scale == 1 or multiplier == point_value * magnifier)]
            if len(candidates) != 1:
                raise ValueError("Ambiguous or inconsistent TradePrice basis versus reference close and multiplier")
            scale = candidates[0]
            if scale != 1:
                basis = "unmagnified_quote"
            elif multiplier != point_value:
                basis = "strategy_quote_full_multiplier"
                divisor = magnifier
            else:
                basis = "strategy_quote"
            normalized_price = price * scale
    notional = normalized_price * point_value
    ibkr_notional = price * multiplier / divisor
    if abs(ibkr_notional - notional) > CENT:
        raise ValueError("IBKR-implied notional differs from strategy notional by more than $0.01")
    return dict(price=normalized_price, multiplier=point_value, price_basis=basis,
                ibkr_price=price, ibkr_multiplier=multiplier, price_magnifier=magnifier,
                ibkr_notional=ibkr_notional, notional=notional)


def normalize(kind, path, *, zone=None, lookup=None, as_of="", commission_sign=None, default_currency="",
              closes=None, trade_zone=None, manual=None):
    raw = list(broker_rows(path))
    accounts = sorted({value for row in raw for name, value in row.items()
                       if name in ACCOUNT_COLUMNS and value}, key=len, reverse=True)
    identifiers = {field(row, "Account", "Account ID", "Account Number", "ClientAccountID", "AcctNumber", "AcctId")
                   for row in raw} - {""}
    if len(identifiers) > 1:
        raise ValueError("Use one broker account per input file")
    lookup = lookup or {}
    closes = closes or {}
    manual = manual or {}

    def redact(value):
        for account in accounts:
            value = re.sub(r"(?<!\w)" + re.escape(account) + r"(?!\w)", "[redacted]", value, flags=re.I)
        return ACCOUNT_ID.sub("[redacted]", value)

    results = []
    for row in raw:
        ref = field(row, "OrderReference", "Order Ref", "OrderRef")
        order_id = field(row, "IBOrderID", "OrderID", "Brokerage Order ID")
        ref = manual_ref(ref, order_id, field(row, "PermID"), manual)
        currency = field(row, "CurrencyPrimary", "Currency", "Base Currency", "FunctionalCurrency",
                         default=default_currency).upper()
        if kind in {"flex", "tws", "ib_api"}:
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
            timestamp_utc = utc(timestamp, zone)
            trade_day = datetime.fromisoformat(timestamp_utc).astimezone(trade_zone or zone or timezone.utc).date().isoformat()
            try:
                pricing = normalize_price(
                    local_symbol, decimal(field(row, "TradePrice", "Price", "Fill Price")), multiplier,
                    closes.get((trade_day, local_symbol)),
                    field(row, "PriceMagnifier") if kind == "ib_api" else lookup.get(("price_magnifier", local_symbol)),
                    manual=ref.startswith("TEST-"),
                )
            except ValueError as error:
                raise ValueError(f"{redact(exec_id)} ({redact(local_symbol)}, {trade_day}): {error}") from None
            result = dict(exec_id=exec_id, order_id=order_id, order_ref=ref,
                          trade_datetime_utc=timestamp_utc, local_symbol=local_symbol,
                          expiry=field(row, "Expiry", "Expiration", "LastTradingDay"),
                          side=signed_side(field(row, "Buy/Sell", "Action", "Side")),
                          qty=qty, commission=cost, currency=currency, **pricing)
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
        if kind in {"flex", "tws", "ib_api"}:
            result["is_manual_test"] = str(result["order_ref"].startswith("TEST-")).lower()
        results.append(result)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("flex", "tws", "ib_api", "orders", "positions", "nav"))
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source-timezone")
    parser.add_argument("--as-of")
    parser.add_argument("--contract-map", type=Path)
    parser.add_argument("--manual-map", type=Path)
    parser.add_argument("--marks", type=Path)
    parser.add_argument("--trade-timezone")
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
                    if row.get("price_magnifier"):
                        lookup[("price_magnifier", row["local_symbol"])] = row["price_magnifier"]
        rows = normalize(args.kind, args.input, zone=ZoneInfo(args.source_timezone) if args.source_timezone else None,
                         lookup=lookup, as_of=args.as_of or "", commission_sign=args.commission_sign,
                         default_currency=args.default_currency, closes=read_closes(args.marks) if args.marks else None,
                         trade_zone=ZoneInfo(args.trade_timezone) if args.trade_timezone else None,
                         manual=read_manual_map(args.manual_map))
        columns = {"flex": FILLS, "tws": FILLS, "ib_api": FILLS, "orders": ORDERS, "positions": POSITIONS, "nav": NAV}
        write_csv(args.output, columns[args.kind], rows)
    except (ValueError, KeyError, OSError) as error:
        parser.exit(2, (str(error) if type(error) is ValueError else "Unable to read mapping inputs or write output") + "\n")


if __name__ == "__main__":
    main()
