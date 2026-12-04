"""Preview, submit, manage and export IBKR paper orders."""

import argparse
import csv
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
import json
import os
from pathlib import Path
import re
import sys
from time import monotonic

if __package__:
    from . import paper_auto_execution as automation
    from .ib_paper_client import CompetingMarketDataSession, make_client
    from .diagnostic_flatten import CB_REF, CB_PERM_ID, FLAT_REF, FLAT_TICKET, FLAT_QTY, FLAT_SYMBOL, RUN_DATE
    from . import ibkr_mapping as mapping
    from .reconcile_ibkr import TICKETS, read_csv
else:
    import paper_auto_execution as automation
    from ib_paper_client import CompetingMarketDataSession, make_client
    from diagnostic_flatten import CB_REF, CB_PERM_ID, FLAT_REF, FLAT_TICKET, FLAT_QTY, FLAT_SYMBOL, RUN_DATE
    import ibkr_mapping as mapping
    from reconcile_ibkr import TICKETS, read_csv

CONFIG = Path(__file__).resolve().parents[2] / "src/config/paper"
TERMINAL = {"Filled", "Cancelled", "ApiCancelled", "Inactive", "Error"}
MUTATIONS = {"place", "cancel", "requote", "flatten"}
ROOT = re.compile(r"(CB|CSC|ZO)[FGHJKMNQUVXZ]\d{1,4}")
D = mapping.decimal
STRATEGY_TICKS = {"CB": Decimal("0.025"), "CSC": Decimal("0.001"), "ZO": Decimal("0.25")}


@contextmanager
def mutation_lock(run_dir, needed):
    if not needed:
        yield
        return
    path = run_dir / ".ibkr_paper.lock"
    try:
        lock = path.open("x", encoding="utf-8")
    except FileExistsError:
        raise ValueError("Another order command owns the run lock. Check TWS and the audit before clearing a stale lock.") from None
    try:
        with lock:
            lock.write(str(os.getpid()) + "\n")
        yield
    finally:
        path.unlink()


def redacted(value, accounts=()):
    value = str(value)
    for account in sorted(accounts, key=len, reverse=True):
        if account:
            value = re.sub(re.escape(account), "[redacted]", value, flags=re.I)
    return mapping.ACCOUNT_ID.sub("[redacted]", value)


def price(value):
    try:
        number = D(value)
        return number if 0 < number < Decimal("1e20") else None
    except ValueError:
        return None


def tick_round(value, tick, *, side=None):
    direction = {"SELL": ROUND_CEILING, "BUY": ROUND_FLOOR}.get(side, ROUND_HALF_UP)
    rounded = (value / tick).quantize(Decimal(1), rounding=direction) * tick
    if rounded <= 0:
        raise ValueError("Tick-rounded price must be positive")
    return rounded


def checked_ticket(row):
    ref, version = row["ticket_id"], row["version"]
    if not ref or ref.upper().startswith("TEST-") or ref.endswith("-R1"):
        raise ValueError("Invalid strategy ticket ID")
    if version not in {"main", "diag_d1"}:
        raise ValueError("Only main and diag_d1 tickets are tradable")
    cfg = json.loads((CONFIG / f"{version}.json").read_text(encoding="utf-8-sig"))
    pair = next((pair for pair in cfg["pairs"] if pair["name"] == row["pair"]), None)
    leg = row["leg"]
    root = ROOT.fullmatch(row["local_symbol"])
    if not cfg["trade_in_paper"] or not pair or not root or leg not in {"a", "b"}:
        raise ValueError(f"{ref}: invalid contract, pair or leg")
    index = ("a", "b").index(leg)
    if (root[1] != pair["assets"][index] or row["currency"] != "USD"
            or row["exchange"] != ("CBOT" if root[1] == "ZO" else "CME")):
        raise ValueError(f"{ref}: contract differs from configured leg")
    qty = D(row["qty"])
    if qty != qty.to_integral_value() or not 0 < qty <= pair["paper_sizing"][f"max_contracts_leg_{leg}"]:
        raise ValueError(f"{ref}: quantity exceeds configured lot limits or is invalid")
    point_value, magnifier = mapping.QUOTE_UNITS[root[1]]
    if D(row["multiplier"]) != point_value or point_value != pair["multipliers"][index]:
        raise ValueError(f"{ref}: ticket multiplier differs from configured point value")
    side, kind = row["side"], row["order_type"]
    tif = row.get("tif") or cfg.get("tif") or ("GTC" if version == "diag_d1" else "DAY")
    limit = price(row.get("limit_price") or row["ref_price"])
    if side not in {"BUY", "SELL"} or kind not in {"LMT", "MKT"} or tif not in {"DAY", "GTC"} or not limit:
        raise ValueError(f"{ref}: invalid side, order type, TIF or price")
    return dict(row, qty=int(qty), tif=tif, limit=limit, point_value=point_value, magnifier=magnifier,
                strategy_tick=STRATEGY_TICKS[root[1]], start_date=cfg.get("start_run_date"))


def broker_fields(order):
    return dict(OrderID=getattr(order, "orderId", 0) or "", PermID=getattr(order, "permId", 0) or "",
                OrderRef=getattr(order, "orderRef", ""))


def order_row(trade):
    return dict(broker_fields(trade.order), Status=trade.orderStatus.status,
                WhyHeld=getattr(trade.orderStatus, "whyHeld", ""),
                ErrorText=" | ".join(entry.message for entry in getattr(trade, "log", []) if entry.errorCode),
                LocalSymbol=trade.contract.localSymbol, Action=trade.order.action,
                Quantity=trade.order.totalQuantity, Filled=getattr(trade.orderStatus, "filled", ""),
                Remaining=getattr(trade.orderStatus, "remaining", ""))


class Session:
    def __init__(self, client, args, run_dir):
        self.ib = client
        self.args = args
        self.accounts = ()
        self.path = run_dir / "ibkr_paper.jsonl"
        self.manual = mapping.read_manual_map(args.manual_map)
        self.contracts = {}

    def auto_guard(self):
        if automation.now_et().date().isoformat() != self.path.parent.name:
            raise ValueError("Auto run date changed")
        if self.stop_file.exists():
            raise ValueError("Automation STOP file exists")

    def log(self, event, **data):
        entry = dict(time=datetime.now(timezone.utc).isoformat(), event=event, **data)
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(redacted(json.dumps(entry, default=str), self.accounts) + "\n")
            if event == "submit_intent":
                stream.flush()
                os.fsync(stream.fileno())

    def request(self, name, *args, describe=None, request=None, **kwargs):
        if getattr(self.args, "auto", False):
            self.auto_guard()
        self.log("request", method=name, details=request)
        try:
            result = getattr(self.ib, name)(*args, **kwargs)
        except Exception as error:
            if getattr(error, "code", None) == 10197:
                refusal = CompetingMarketDataSession()
                self.log("market_data_refusal", code=10197, message=str(refusal))
                raise refusal from error
            self.log("response_error", method=name, message=str(error))
            raise
        response = describe(result) if describe else len(result) if isinstance(result, list) else None
        self.log("response", method=name, details=response)
        return result

    def connect(self):
        self.request("connect", self.args.host, self.args.port, clientId=self.args.client_id,
                     request=dict(host=self.args.host, port=self.args.port, client_id=self.args.client_id))
        self.accounts = tuple(self.request("managedAccounts", describe=len))
        if not self.accounts or any(not account.startswith("DU") for account in self.accounts):
            raise ValueError("Every managed account must have a DU prefix")
        if len(self.accounts) != 1:
            raise ValueError("Connect with a login managing exactly one paper account")
        if hasattr(self.ib, "errorEvent"):
            self.ib.errorEvent += lambda req, code, message, _: self.log(
                "broker_message", request_id=req, code=code, message=message)
            self.ib.orderStatusEvent += lambda trade: self.log("order_status", **order_row(trade))

    def references(self, order):
        fields = broker_fields(order)
        explicit = fields["OrderRef"]
        effective = mapping.manual_ref(explicit, fields["OrderID"], fields["PermID"], self.manual)
        return effective

    def open_orders(self):
        return self.request("reqAllOpenOrders", describe=lambda rows: [order_row(row) for row in rows])

    def executions(self):
        return self.request("reqExecutions", describe=lambda rows: [
            dict(broker_fields(row.execution), exec_id=row.execution.execId) for row in rows])

    def completed(self):
        return self.request("reqCompletedOrders", False,
                            describe=lambda rows: [order_row(row) for row in rows])

    def positions(self):
        return self.request("reqPositions", describe=lambda rows: [
            dict(symbol=row.contract.localSymbol, qty=row.position) for row in rows])

    def qualify_contract(self, ticket):
        symbol = ticket["local_symbol"]
        contract = self.ib.contract_factory(secType="FUT", localSymbol=symbol,
                                            exchange=ticket["exchange"], currency="USD")
        qualified = self.request("qualifyContracts", contract, request=symbol)
        if len(qualified) != 1 or not qualified[0]:
            raise ValueError(f"{symbol}: contract did not qualify uniquely")
        contract = qualified[0]
        if (contract.localSymbol, contract.secType, contract.exchange, contract.currency) != (
                symbol, "FUT", ticket["exchange"], "USD"):
            raise ValueError(f"{symbol}: qualified contract differs from ticket")
        details = self.details(contract)
        tick = price(details.minTick)
        if (D(details.contract.multiplier) != ticket["point_value"] * ticket["magnifier"]
                or D(details.priceMagnifier) != ticket["magnifier"] or not tick):
            raise ValueError(f"{symbol}: inconsistent multiplier, price magnifier or tick")
        if tick != ticket["strategy_tick"] and tick * ticket["magnifier"] != ticket["strategy_tick"]:
            raise ValueError(f"{symbol}: API tick does not match a supported quote unit")
        return contract, ticket["strategy_tick"]

    def qualify(self, ticket):
        symbol = ticket["local_symbol"]
        contract, tick = self.qualify_contract(ticket)
        bid, ask, last = self.quote(contract, live=ticket.get("at_mid", False))
        mid = (bid + ask) / 2 if bid and ask and bid <= ask else None
        reference = mid or last
        if ticket.get("at_mid") and mid is None:
            raise ValueError(f"{symbol}: flatten requires a current two-sided quote")
        if not reference:
            raise ValueError(f"{symbol}: no usable snapshot mid or last")
        if ticket.get("at_mid"):
            return contract, tick, tick_round(mid, tick, side=ticket["side"]), bid, ask, last, mid
        if not reference / 2 <= ticket["limit"] <= reference * 2:
            raise ValueError(f"{symbol}: limit/reference outside 0.5x to 2x of current market")
        limit = tick_round(ticket["limit"], tick)
        if not reference / 2 <= limit <= reference * 2:
            raise ValueError(f"{symbol}: rounded limit outside 0.5x to 2x of current market")
        return contract, tick, limit, bid, ask, last, mid

    def details(self, contract):
        symbol = contract.localSymbol
        if symbol not in self.contracts:
            rows = self.request("reqContractDetails", contract, request=symbol, describe=lambda rows: [
                dict(multiplier=row.contract.multiplier, magnifier=row.priceMagnifier, min_tick=row.minTick)
                for row in rows])
            if len(rows) != 1:
                raise ValueError(f"{symbol}: expected one contract detail")
            self.contracts[symbol] = rows[0]
        return self.contracts[symbol]

    def quote(self, contract, *, live=False, seconds=None):
        config = self.auto_config if getattr(self.args, "auto", False) else automation.settings()[0]
        modes = [(1, "stream"), (3, "stream")]
        if hasattr(self.ib, "delayed_snapshot"):
            modes.append((3, "snapshot"))
        timeout = config["quote_timeout_seconds"]
        if seconds is not None:
            timeout = min(timeout, seconds / len(modes))
        for data_type, source in modes:
            try:
                if source == "snapshot":
                    row = self.request("delayed_snapshot", contract, timeout, request=contract.localSymbol)
                elif hasattr(self.ib, "fresh_quote"):
                    row = self.request("fresh_quote", contract, timeout,
                                       data_type, request=dict(symbol=contract.localSymbol, data_type=data_type))
                else:
                    self.request("reqMarketDataType", data_type, request=data_type)
                    rows = self.request("reqTickers", contract, request=contract.localSymbol)
                    if len(rows) != 1:
                        continue
                    row = rows[0]
            except Exception as error:
                if isinstance(error, TimeoutError) or getattr(error, "code", None) == 354:
                    continue
                raise
            actual_type = getattr(row, "marketDataType", data_type)
            delayed = actual_type in {3, 4}
            if actual_type not in {1, 3, 4}:
                continue
            bid, ask, last = price(row.bid), price(row.ask), price(row.last)
            if not ((bid and ask and bid <= ask) or (last and not live)):
                continue
            stamp = getattr(row, "time", None)
            accepted = not (live and delayed and not config["allow_delayed_quotes"])
            self.log("quote_type", symbol=contract.localSymbol, data_type=actual_type, quote_source=source,
                     quote_timestamp=stamp or datetime.now(timezone.utc).isoformat(),
                     timestamp_source="IBKR API receipt" if stamp else "local receipt",
                     outcome="delayed quote used" if delayed and accepted else
                             "quote used" if accepted else "delayed quote refused",
                     bid=bid, ask=ask, last=last)
            if not accepted:
                raise ValueError(f"{contract.localSymbol}: delayed-only quote, refused placement")
            return bid, ask, last
        raise TimeoutError(f"{contract.localSymbol}: neither live nor delayed quote arrived")

    def delayed_last(self, contract):
        today = automation.now_et().date()
        if not self.auto_config["allow_delayed_quotes"]:
            return None, None
        try:
            ticker = self.request("fresh_quote", contract, self.auto_config["quote_timeout_seconds"],
                                  3, last_trade_day=today, request=contract.localSymbol)
        except Exception as error:
            if isinstance(error, TimeoutError) or getattr(error, "code", None) == 354:
                return None, None
            raise
        timestamp = getattr(ticker, "delayedLastTimestamp", None)
        if (ticker.marketDataType in {3, 4} and timestamp and timestamp.tzinfo
                and timestamp.astimezone(automation.ET).date() == today):
            return price(ticker.last), timestamp
        return None, None

    def intents(self):
        return {row["ref"] for line in self.path.read_text(encoding="utf-8").splitlines()
                if (row := json.loads(line))["event"] == "submit_intent"}

    def submit(self, ticket, contract, quantity, limit, ref, *, on_result=None):
        fields = dict(action=ticket["side"], totalQuantity=quantity, orderType=ticket["order_type"],
                      orderRef=ref, tif=ticket["tif"], account=self.accounts[0])
        if ticket["order_type"] == "LMT":
            fields["lmtPrice"] = float(limit)
        self.log("submit_intent", ref=ref, symbol=contract.localSymbol, **fields)
        trade = self.request("placeOrder", contract, self.ib.order_factory(**fields),
                             request=ref, describe=order_row)
        acknowledged = {"PreSubmitted", "Submitted", "Filled"}
        await_status(self.ib, trade, acknowledged | TERMINAL)
        result = order_row(trade)
        self.log("submit_result", **result)
        if on_result:
            on_result(result)
        if trade.orderStatus.status not in acknowledged:
            raise ValueError(f"{ref}: broker returned {trade.orderStatus.status}")

    def cancel(self, target, working, *, before_cancel=None):
        order = target.order
        if not order.orderId or order.clientId != self.args.client_id:
            if self.args.client_id != 0 or not order.permId:
                raise ValueError("Order is not owned by this client. For manual orders use client ID 0 and perm_id.")
            if any(not trade.order.orderId and trade.order.permId != order.permId for trade in working):
                raise ValueError("Binding would affect other unbound orders. Use TWS to manage this order.")
            bound = self.request("bind_manual_order", order.permId, request=order.permId,
                                 describe=lambda rows: [order_row(row) for row in rows])
            matches = [trade for trade in bound if trade.order.permId == order.permId
                       and trade.order.orderId and trade.order.clientId == 0]
            if len(matches) != 1:
                raise ValueError("TWS did not bind the mapped order to client ID 0")
            if ref := self.references(order):
                self.manual.setdefault(("perm_id", str(order.permId)), ref)
            target = matches[0]
            order = target.order
        if before_cancel:
            before_cancel(target)
        response = self.request("cancelOrder", order, request=broker_fields(order),
                                describe=lambda trade: order_row(trade) if trade else None)
        if response is None:
            raise ValueError("Broker did not track the cancellation")
        await_status(self.ib, response, TERMINAL - {"Inactive", "Error"})
        self.log("cancel_result", **order_row(response))
        return response


def await_status(ib, trade, statuses):
    deadline = monotonic() + 15
    while trade.orderStatus.status not in statuses:
        if monotonic() >= deadline or not ib.isConnected():
            raise ValueError("Broker acknowledgement missing. Check TWS before retrying.")
        ib.sleep(0.2)


def signed(side, qty):
    return qty if mapping.signed_side(side) == "BUY" else -qty


def check_positions(session, ticket_path, tickets, positions, executions, working):
    first = tickets[0]
    version, run_date, pair = (first[name] for name in ("version", "run_date", "pair"))
    signal, = read_csv(ticket_path.with_name("signal_log.csv"), (
        "version run_date pair action contract_a contract_b current_qty_a current_qty_b target_qty_a target_qty_b".split()
    ))
    if (signal["version"], signal["run_date"], signal["pair"]) != (version, run_date, pair):
        raise ValueError("Ticket book, date or pair differs from its signal")
    if signal["action"] in {"hold", "none"}:
        raise ValueError("Signal does not authorize orders")
    baseline = read_csv(ticket_path.with_name("positions_input.csv"), mapping.POSITIONS)
    cfg = json.loads((CONFIG / f"{version}.json").read_text(encoding="utf-8-sig"))
    roots = next(row["assets"] for row in cfg["pairs"] if row["name"] == pair)

    def in_scope(symbol):
        match = ROOT.fullmatch(symbol)
        return match and match[1] in roots

    expected = Counter()
    for row in baseline:
        symbol = row["local_symbol"]
        qty = D(row["qty"])
        if (row["as_of"] != run_date or symbol in expected or not in_scope(symbol)
                or qty != qty.to_integral_value()):
            raise ValueError("Invalid or duplicate position snapshot row")
        expected[symbol] = qty
    actual = Counter({row.contract.localSymbol: D(row.position) for row in positions
                      if in_scope(row.contract.localSymbol)})
    by_ref = {ticket["ticket_id"]: ticket for ticket in tickets}
    executed = Counter()
    seen = set()
    for fill in executions:
        execution = fill.execution
        ref = session.references(execution).removesuffix("-R1")
        if ref not in by_ref or execution.execId in seen:
            continue
        seen.add(execution.execId)
        ticket = by_ref[ref]
        qty = D(execution.shares)
        if (fill.contract.localSymbol != ticket["local_symbol"]
                or mapping.signed_side(execution.side) != ticket["side"]
                or qty <= 0 or qty != qty.to_integral_value()):
            raise ValueError("Matched execution contradicts its ticket")
        executed[ref] += qty
        if executed[ref] > ticket["qty"]:
            raise ValueError("Matched executions exceed the ticket quantity")
    deltas = Counter()
    symbols = set()
    for ticket in tickets:
        symbol, leg, side = (ticket[name] for name in ("local_symbol", "leg", "side"))
        qty = signed(side, ticket["qty"])
        held = expected[symbol]
        if (symbol in symbols
                or (ticket["version"], ticket["run_date"], ticket["pair"]) != (version, run_date, pair)
                or (ticket["reason"] == "entry" and (held or symbol != signal[f"contract_{leg}"]))
                or (symbol != signal[f"contract_{leg}"] and (not held or qty != -held))
                or (ticket["reason"] in {"exit", "stop", "time_exit", "precedence"} and qty != -held)):
            raise ValueError("Ticket side, lot count or contract contradicts the expected position")
        symbols.add(symbol)
        deltas[leg] += qty
    for leg, root in zip(("a", "b"), roots):
        held = sum(qty for sym, qty in expected.items() if ROOT.fullmatch(sym)[1] == root)
        if held != D(signal[f"current_qty_{leg}"]) or held + deltas[leg] != D(signal[f"target_qty_{leg}"]):
            raise ValueError("Ticket deltas contradict the signal current or target position")
    for ref, qty in executed.items():
        ticket = by_ref[ref]
        expected[ticket["local_symbol"]] += signed(ticket["side"], qty)
    if actual != expected:
        raise ValueError("Broker positions differ from the input snapshot plus matched executions")
    for trade in working:
        if (in_scope(trade.contract.localSymbol) and trade.orderStatus.status not in TERMINAL
                and session.references(trade.order).removesuffix("-R1") not in by_ref):
            raise ValueError("Unrelated open order in a strategy contract")


def pnl_number(value):
    try:
        number = D(value)
        return str(number) if abs(number) < Decimal("1e100") else "unavailable"
    except (ValueError, ArithmeticError):
        return "unavailable"


def export_pnl(session, positions, *, seconds=5):
    fields = ("dailyPnL", "unrealizedPnL", "realizedPnL")
    requests = [("account", "", None, fields)]
    requests += [("position", row.contract.localSymbol, row.contract.conId, (*fields, "value", "position"))
                 for row in positions if re.fullmatch(r"(CB|CSC)[FGHJKMNQUVXZ]\d{1,4}", row.contract.localSymbol)
                 and row.position]
    subscriptions = []
    output = []
    try:
        for scope, symbol, conid, metrics in requests:
            args = (session.accounts[0], "") if conid is None else (session.accounts[0], "", conid)
            row = dict(Scope=scope, LocalSymbol=symbol, Timestamp="unavailable",
                       **{key: "unavailable" for key in (*fields, "value", "position")})
            output.append(row)
            request, cancel = ("reqPnL", "cancelPnL") if conid is None else ("reqPnLSingle", "cancelPnLSingle")
            try:
                subscription = session.request(request, *args, request=symbol or "account")
            except Exception as error:
                session.log("pnl_unavailable", scope=scope, symbol=symbol, message=str(error))
                continue
            subscriptions.append((subscription, row, metrics, cancel, args))
        deadline = monotonic() + seconds
        while subscriptions:
            for subscription, row, metrics, _, _ in subscriptions:
                values = {key: pnl_number(getattr(subscription, key, None)) for key in metrics}
                if all(values[key] == "unavailable" for key in metrics if key != "position"):
                    continue
                if row["Timestamp"] == "unavailable" or any(row[key] != value for key, value in values.items()):
                    row.update(values, Timestamp=datetime.now(timezone.utc).isoformat())
            remaining = deadline - monotonic()
            if remaining <= 0 or all(all(row[key] != "unavailable" for key in metrics)
                                     for _, row, metrics, _, _ in subscriptions):
                break
            try:
                session.ib.sleep(min(0.1, remaining))
            except Exception as error:
                session.log("pnl_unavailable", message=str(error))
                break
    finally:
        for _, row, _, cancel, args in subscriptions:
            try:
                session.request(cancel, *args, request=row["LocalSymbol"] or "account")
            except Exception as error:
                session.log("pnl_cancel_failed", message=str(error))
    return output


def export(session, run_dir, *, broker_state=None):
    out = run_dir / "ibkr"
    out.mkdir(exist_ok=True)
    if broker_state is None:
        working, completed = session.open_orders(), session.completed()
        executions, positions = session.executions(), session.positions()
    else:
        working, completed, executions, positions = broker_state
    try:
        summary = session.request("accountSummary")
    except Exception as error:
        session.log("account_summary_unavailable", message=str(error))
        summary = []
    received = datetime.now(timezone.utc).isoformat()
    tags = []
    for tag in ("NetLiquidation", "UnrealizedPnL", "RealizedPnL"):
        matches = [row for row in summary if row.tag == tag and row.account == session.accounts[0]]
        value = pnl_number(matches[0].value) if len(matches) == 1 else "unavailable"
        tags.append(dict(Tag=tag, Value=value, Currency=matches[0].currency if len(matches) == 1 else "unavailable",
                         Timestamp=received if value != "unavailable" else "unavailable"))
    pnl = export_pnl(session, positions)
    day = (automation.now_et() if getattr(session.args, "auto", False)
           else datetime.now(automation.ET)).date().isoformat()
    contracts = {}
    for row in [*working, *completed, *executions, *positions]:
        if row.contract.localSymbol:
            contracts[row.contract.localSymbol] = row.contract

    def write(name, fields, rows):
        mapping.write_csv(out / name, fields.split(),
                          ({key: redacted(value, session.accounts) for key, value in row.items()} for row in rows))

    snapshots = {}
    for symbol, contract in sorted(contracts.items()):
        details = session.details(contract)
        try:
            if getattr(session.args, "auto", False) and not session.args.quotes:
                bid = ask = last = None
            else:
                bid, ask, last = session.quote(contract)
        except Exception as error:
            session.log("snapshot_price_unavailable", symbol=symbol, message=str(error))
            bid = ask = last = None
        snapshots[symbol] = dict(local_symbol=symbol, conid=contract.conId,
                                 symbol=getattr(contract, "symbol", ""), exchange=contract.exchange,
                                 currency=contract.currency, expiry=contract.lastTradeDateOrContractMonth,
                                 multiplier=details.contract.multiplier, price_magnifier=details.priceMagnifier,
                                 min_tick=details.minTick, bid=bid or "", ask=ask or "", last=last or "")

    fills = []
    # reqExecutions may finish before commission messages arrive. The cached
    # fill receives commission reports even if reqExecutions returns a new copy.
    cached_fills = {}
    if executions and hasattr(session.ib, "fills"):
        session.ib.sleep(1)
        cached_fills = {fill.execution.execId: fill for fill in session.ib.fills()}
    for fill in executions:
        ex = fill.execution
        report = cached_fills.get(ex.execId, fill).commissionReport
        snapshot = snapshots[fill.contract.localSymbol]
        fields = broker_fields(ex)
        fields["OrderRef"] = session.references(ex)
        fills.append(dict(fields, ExecID=ex.execId, DateTime=ex.time.isoformat(),
                          LocalSymbol=snapshot["local_symbol"], Expiry=snapshot["expiry"],
                          Multiplier=snapshot["multiplier"], PriceMagnifier=snapshot["price_magnifier"],
                          Currency=snapshot["currency"],
                          Side=ex.side, Quantity=ex.shares, TradePrice=ex.price,
                          Commission=report.commission if report.execId == ex.execId else "",
                          CommissionCurrency=report.currency if report.execId == ex.execId else ""))
    orders = [dict(order_row(trade), OrderRef=session.references(trade.order))
              for trade in [*working, *completed]]
    nav = [dict(Date=day, NetLiquidation=tags[0]["Value"], Currency=tags[0]["Currency"],
                Timestamp=tags[0]["Timestamp"])]
    write("ib_api_executions.csv", "OrderID PermID OrderRef ExecID DateTime LocalSymbol Expiry Multiplier "
          "PriceMagnifier Currency Side Quantity TradePrice Commission CommissionCurrency", fills)
    write("broker_orders_raw.csv", "OrderID PermID OrderRef Status WhyHeld ErrorText LocalSymbol "
          "Action Quantity Filled Remaining", orders)
    write("flex_positions_raw.csv", "AsOf LocalSymbol Qty AvgCost",
          (dict(AsOf=day, LocalSymbol=row.contract.localSymbol, Qty=row.position, AvgCost=row.avgCost)
           for row in positions))
    write("flex_nav_raw.csv", "Date NetLiquidation Currency Timestamp", nav)
    write("account_summary.csv", "Tag Value Currency Timestamp", tags)
    write("ib_api_pnl.csv", "Scope LocalSymbol Timestamp dailyPnL unrealizedPnL realizedPnL value position", pnl)
    write("position_dates.csv", "date", [dict(date=day)])
    write("contract_snapshot.csv", "local_symbol conid symbol exchange currency expiry multiplier price_magnifier "
          "min_tick bid ask last", snapshots.values())


def reject_cb_fill(trade):
    if trade.orderStatus.status == "Filled" or D(trade.orderStatus.filled) != 0 or getattr(trade, "fills", []):
        raise ValueError("CB has a fill. Stop Amendment 1 flatten and ask Pu how to handle any partial fill.")


def flatten_state(session, *, cancelled=False):
    working, completed = session.open_orders(), session.completed()
    fills, positions = session.executions(), session.positions()
    for fill in fills:
        if (getattr(fill.execution, "permId", None) == CB_PERM_ID
                or session.references(fill.execution) == CB_REF):
            raise ValueError("CB has a fill. Stop Amendment 1 flatten and ask Pu how to handle any partial fill.")
        if session.references(fill.execution) == FLAT_REF:
            raise ValueError(f"{FLAT_REF} already has an execution")
    for trade in [*working, *completed]:
        if trade.order.permId == CB_PERM_ID or session.references(trade.order) == CB_REF:
            reject_cb_fill(trade)
        if session.references(trade.order) == FLAT_REF:
            raise ValueError(f"{FLAT_REF} already exists at the broker")
    if FLAT_REF in session.intents() or session.path.with_name(FLAT_TICKET).exists():
        raise ValueError(f"{FLAT_REF} already has a recorded submission or ticket")
    dairy_positions = Counter()
    for row in positions:
        symbol = row.contract.localSymbol
        root = ROOT.fullmatch(symbol)
        if root and root[1] in {"CB", "CSC"}:
            dairy_positions[symbol] += D(row.position)
    if dairy_positions != Counter({FLAT_SYMBOL: -FLAT_QTY}):
        raise ValueError("Flatten requires exactly -2 CSCF7 and no other CB or CSC position")
    active = [trade for trade in working if trade.orderStatus.status not in TERMINAL]
    targets = [trade for trade in active if trade.order.permId == CB_PERM_ID]
    for trade in active:
        root = ROOT.fullmatch(trade.contract.localSymbol)
        if root and root[1] in {"CB", "CSC"} and trade.order.permId != CB_PERM_ID:
            raise ValueError("Unrelated working CB or CSC order. Review in TWS.")
    if cancelled:
        if targets:
            raise ValueError("CB cancellation is not reflected in open orders")
        return
    if len(targets) != 1:
        raise ValueError("Expected one working CB order. Check the CB order in TWS.")
    target, = targets
    if (session.references(target.order) != CB_REF
            or (target.contract.localSymbol, target.order.action, D(target.order.totalQuantity),
                target.order.orderType, target.order.tif) != ("CBF7", "BUY", 1, "LMT", "GTC")):
        raise ValueError("Mapped CB broker order contradicts the Amendment 1 ticket")
    return target, active


def flatten(session, confirm):
    args = session.args
    if args.client_id != 0:
        raise ValueError("Flatten requires client ID 0 to bind the manual CB order")
    if session.manual.get(("perm_id", str(CB_PERM_ID))) != CB_REF:
        raise ValueError(f"Manual map must link PermID {CB_PERM_ID} to {CB_REF}")
    ticket = checked_ticket(dict(ticket_id=FLAT_REF, run_date=RUN_DATE, pair="CBCSC",
                                 version="diag_d1", leg="b", local_symbol=FLAT_SYMBOL,
                                 exchange="CME", currency="USD", multiplier=20000, side="BUY",
                                 qty=FLAT_QTY, order_type="LMT", tif="DAY", ref_price="1", at_mid=True))
    target, working = flatten_state(session)
    contract, _, limit, bid, ask, _, mid = session.qualify(ticket)
    session.log("flatten_quote", phase="preview", ref=FLAT_REF, bid=bid, ask=ask, mid=mid, rounded=limit)
    print(f"Cancel {CB_REF} (PermID {CB_PERM_ID}); then BUY {FLAT_QTY} {FLAT_SYMBOL} "
          f"LMT {limit} DAY, orderRef {FLAT_REF}. Bid {bid}, ask {ask}, mid {mid}.")
    if args.preview:
        return
    confirm("After verifying the close of the next session that traded both legs, type yes to flatten: ")
    target, working = flatten_state(session)
    contract, _, limit, bid, ask, _, mid = session.qualify(ticket)
    session.log("flatten_quote", phase="confirmed", ref=FLAT_REF, bid=bid, ask=ask, mid=mid, rounded=limit)
    cancelled = session.cancel(target, working, before_cancel=reject_cb_fill)
    reject_cb_fill(cancelled)
    if cancelled.orderStatus.status not in {"Cancelled", "ApiCancelled"}:
        raise ValueError("Flatten requires confirmed CB cancellation")
    flatten_state(session, cancelled=True)
    entry = {key: ticket[key] for key in TICKETS if key in ticket}
    entry.update(ref_price=mid, limit_price=limit, tif="DAY", reason="amendment_1_flatten",
                 signal_bar_date=RUN_DATE)
    with session.path.with_name(FLAT_TICKET).open("x", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=[*TICKETS, "limit_price", "tif"])
        writer.writeheader()
        writer.writerow(entry)
        out.flush()
        os.fsync(out.fileno())
    session.submit(ticket, contract, FLAT_QTY, limit, FLAT_REF)
    session.log("flatten_result", ref=FLAT_REF, outcome="spread position not established due to CB liquidity")


def execute(session, ticket_path, tickets, confirm):
    args = session.args
    if args.command == "export":
        export(session, args.run_dir)
        return
    if args.command == "flatten":
        flatten(session, confirm)
        return
    working = session.open_orders()
    fills = session.executions()
    positions = session.positions()
    working = [trade for trade in working if trade.orderStatus.status not in TERMINAL]
    open_refs = {session.references(trade.order) for trade in working}
    fill_refs = {session.references(fill.execution) for fill in fills}
    if args.command in {"preview", "place"}:
        print("Open orders:", redacted([order_row(row) for row in working], session.accounts))
        print("Positions:", [(row.contract.localSymbol, row.position) for row in positions])
        print("Ticket | Action | Qty | Limit (strategy) | Rounded limit (API) | Bid / Ask / Last | Duplicate")
        qualified = []
        duplicate_refs = open_refs | fill_refs | session.intents()
        for ticket in tickets:
            ref = ticket["ticket_id"]
            quote = session.qualify(ticket)
            _, _, limit, bid, ask, last, _ = quote
            duplicate = bool({ref, ref + "-R1"} & duplicate_refs)
            qualified.append((ticket, quote, duplicate))
            print(f"{ref} | {ticket['side']} | {ticket['qty']} | {ticket['limit']} | {limit}"
                  f" | {bid} / {ask} / {last} | {duplicate}")
        if args.command == "preview" or not any(not duplicate for _, _, duplicate in qualified):
            return
        check_positions(session, ticket_path, tickets, positions, fills, working)
        confirm("Type yes to submit the displayed eligible paper orders: ")
        confirmed = [(ticket, session.qualify(ticket)) for ticket, _, duplicate in qualified if not duplicate]
        for ticket, quote in confirmed:
            ref = ticket["ticket_id"]
            current_orders = session.open_orders()
            current_fills = session.executions()
            refs = {session.references(trade.order) for trade in current_orders}
            refs.update(session.references(fill.execution) for fill in current_fills)
            if {ref, ref + "-R1"} & refs:
                session.log("duplicate", ref=ref)
                continue
            check_positions(session, ticket_path, tickets, session.positions(), current_fills, current_orders)
            contract, _, limit, *_ = quote
            session.submit(ticket, contract, ticket["qty"], limit, ref)
        return

    ref = args.ticket_id
    replacement = ref + "-R1"
    if args.command == "requote":
        completed_refs = {session.references(trade.order) for trade in session.completed()}
        if replacement in open_refs | fill_refs | completed_refs | session.intents():
            raise ValueError("A requote already exists for this ticket")
    matches = [trade for trade in working if session.references(trade.order) == ref]
    if len(matches) != 1:
        raise ValueError("Expected exactly one matching open order")
    target = matches[0]
    if args.command == "cancel":
        confirm(f"Type yes to cancel paper order {ref}: ")
        session.cancel(target, working)
        return

    if target.order.permId == CB_PERM_ID:
        raise ValueError("The Amendment 1 CB order already used its one requote. See the Monday checklist.")

    ticket = next((ticket for ticket in tickets if ticket["ticket_id"] == ref), None)
    if (not ticket or ticket["version"] != "diag_d1" or ticket["run_date"] != ticket["start_date"]
            or ticket["order_type"] != "LMT" or ticket["tif"] != "GTC"):
        raise ValueError("Requote requires an initial D1 LMT GTC ticket")
    if (target.contract.localSymbol != ticket["local_symbol"] or target.order.action != ticket["side"]
            or D(target.order.totalQuantity) != ticket["qty"] or target.order.orderType != "LMT"
            or target.order.tif != "GTC"):
        raise ValueError("Mapped broker order contradicts the D1 ticket")
    contract, tick, _, bid, ask, _, mid = session.qualify(ticket)
    if mid is None:
        raise ValueError("Requote requires a valid bid and ask")
    check_positions(session, ticket_path, tickets, positions, fills, working)
    confirm("At the close of the first session on which both legs traded, type yes to requote: ")
    # Refresh the market before sacrificing the original order.
    bid, ask, _ = session.quote(contract, live=True)
    if not bid or not ask or bid > ask:
        raise ValueError("Requote requires a valid current bid and ask")
    mid = (bid + ask) / 2
    limit = tick_round(mid, tick, side=ticket["side"])
    session.log("requote_quote", ref=ref, bid=bid, ask=ask, mid=mid, rounded=limit)
    cancelled = session.cancel(target, working)
    if cancelled.orderStatus.status == "Filled":
        return
    remainder = ticket["qty"] - D(cancelled.orderStatus.filled)
    if remainder == 0:
        return
    if remainder < 0 or remainder != remainder.to_integral_value():
        raise ValueError("Unexpected filled quantity after cancellation")
    fills = session.executions()
    filled = sum(D(fill.execution.shares) for fill in {fill.execution.execId: fill for fill in fills}.values()
                 if session.references(fill.execution) == ref)
    if filled != ticket["qty"] - remainder:
        raise ValueError("Execution report and final cancellation fill count disagree")
    check_positions(session, ticket_path, tickets, session.positions(), fills, session.open_orders())
    session.submit(ticket, contract, int(remainder), limit, replacement)


def main(argv=None, *, client_factory=make_client, input_fn=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("preview", "place", "requote", "cancel", "export", "flatten", "recovery-window"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--auto", action="store_true")
        cmd.add_argument("--scheduled", action="store_true")
        cmd.add_argument("--quotes", action="store_true")
        cmd.add_argument("--closing", action="store_true")
        cmd.add_argument("--host", default="127.0.0.1")
        cmd.add_argument("--port", type=int, default=7497)
        cmd.add_argument("--client-id", type=int, default=77)
        cmd.add_argument("--manual-map", type=Path)
        if name in {"preview", "place", "requote"}:
            cmd.add_argument("--tickets", type=Path)
        cmd.add_argument("--run-dir", type=Path)
        if name in {"requote", "cancel"}:
            cmd.add_argument("--ticket-id", required=name == "cancel")
        if name == "requote":
            cmd.add_argument("--mid", action="store_true")
        if name == "flatten":
            mode = cmd.add_mutually_exclusive_group()
            mode.add_argument("--preview", action="store_true")
            mode.add_argument("--yes", action="store_true")
        elif name in MUTATIONS:
            cmd.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)

    def confirm(prompt):
        if input_fn is None and not sys.stdin.isatty():
            raise ValueError("An interactive terminal is required")
        if (input_fn or input)(prompt).strip() != "yes":
            raise ValueError("Paper operation declined")

    session = None
    auto_dir = None
    try:
        if args.command == "recovery-window" and not args.auto:
            raise ValueError("Recovery window requires auto mode")
        if args.auto:
            config, runs, stop_file = automation.settings()
            auto_dir = runs / automation.now_et().date().isoformat()
            auto_dir.mkdir(parents=True, exist_ok=True)
            if args.run_dir and args.run_dir.resolve() != auto_dir.resolve():
                raise ValueError("Auto requires today's run directory")
        if args.port not in {7497, 4002}:
            raise ValueError("Only paper ports 7497 and 4002 are allowed")
        if args.client_id < 0:
            raise ValueError("Client ID must be nonnegative")
        if args.auto:
            if (args.command == "preview" or args.host != "127.0.0.1" or args.client_id != config["client_id"]
                    or args.manual_map or getattr(args, "yes", False) or getattr(args, "preview", False)):
                raise ValueError("Auto requires local paper broker, configured client ID and no manual mode options")
            if args.scheduled and (args.command != "place" or args.tickets):
                raise ValueError("Scheduled mode requires canonical daily placement")
            if args.closing and args.command != "export":
                raise ValueError("Closing mode requires export")
            if auto_dir.name < config["start_date"]:
                raise ValueError("Amendment 2 has not reached its start date")
            if stop_file.exists():
                raise ValueError("Automation STOP file exists")
            with mutation_lock(runs.parent, True):
                session = Session(client_factory(), args, auto_dir)
                session.auto_config, session.stop_file = config, stop_file
                session.log("auto_start", command=args.command)
                try:
                    session.connect()
                    automation.run(session, sys.modules[__name__], getattr(args, "tickets", None))
                    session.log("auto_complete", command=args.command)
                finally:
                    session.ib.disconnect()
                    session.log("disconnected")
            return 0
        if args.command in MUTATIONS and not (args.yes or getattr(args, "preview", False)):
            raise ValueError("--yes is required for order operations")
        if hasattr(args, "ticket_id") and (not args.ticket_id or args.ticket_id.upper().startswith("TEST-")):
            raise ValueError("Invalid strategy ticket ID")
        path = getattr(args, "tickets", None)
        if args.command in {"place", "preview"} and not path:
            raise ValueError("--tickets is required")
        if args.command in {"export", "cancel", "flatten"} and not args.run_dir:
            raise ValueError("--run-dir is required")
        if args.command == "requote" and not (args.mid and args.ticket_id):
            raise ValueError("Requote requires --mid and --ticket-id")
        if args.command == "requote" and path is None:
            matched = re.match(r"DIAG-(\d{4})(\d{2})(\d{2})-", args.ticket_id)
            if not matched:
                raise ValueError("Supply --tickets for this ticket ID")
            path = Path("data/paper/runs") / "-".join(matched.groups()) / "diag_d1/order_ticket.csv"
        tickets = [checked_ticket(row) for row in read_csv(path, TICKETS)] if path else []
        if len({row["ticket_id"] for row in tickets}) != len(tickets):
            raise ValueError("Duplicate ticket IDs in ticket file")
        if path and not tickets:
            print("No tickets.")
            return 0
        run_dir = path.parent if path else args.run_dir
        run_dir.mkdir(parents=True, exist_ok=True)
        with mutation_lock(run_dir, args.command in MUTATIONS and args.yes):
            session = Session(client_factory(), args, run_dir)
            try:
                session.connect()
                execute(session, path, tickets, confirm)
            finally:
                session.ib.disconnect()
                session.log("disconnected")
        return 0
    except Exception as error:
        message = redacted(str(error) or type(error).__name__, session.accounts if session else ())
        if session:
            try:
                session.log("failure", message=message)
            except OSError:
                pass
        elif auto_dir:
            with (auto_dir / "ibkr_paper.jsonl").open("a", encoding="utf-8") as audit:
                audit.write(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(),
                                            event="failure", message=message)) + "\n")
        print(message, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
