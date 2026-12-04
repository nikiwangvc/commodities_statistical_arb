"""Amendment 2 account ledger and order lifecycle for the paper CLI."""

from collections import Counter
from datetime import date, datetime, timedelta
import csv
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import json
import os
from pathlib import Path
import re
from time import monotonic
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
HOURS_ZONES = {
    "US/Central": "America/Chicago", "CST": "America/Chicago",
    "US/Eastern": "America/New_York", "EST": "America/New_York",
}
TERMINAL = {"Filled", "Cancelled", "ApiCancelled", "Error"}
BOOKS = ("main", "diag_d1")
QUOTE_FALLBACK_START = "2026-12-03"
QUOTE_RETRY_SECONDS = 60


def now_et():
    return datetime.now(ET)


def settings():
    root = Path(__file__).resolve().parents[2]
    config = json.loads((root / "src/config/paper/automation.json").read_text(encoding="utf-8-sig"))
    return config, root / config["runs"], root / config["stop_file"]


def session_span(details, now):
    tz = ZoneInfo(HOURS_ZONES.get(details.timeZoneId, details.timeZoneId))
    hours = details.liquidHours or details.tradingHours
    if not hours:
        raise ValueError("Broker did not supply regular trading hours")
    spans = []
    for segment in re.split("[;,]", hours):
        if not segment or segment.endswith(":CLOSED"):
            continue
        opening, closing = segment.split("-")
        if ":" not in closing:
            closing = opening.split(":")[0] + ":" + closing
        start, end = (datetime.strptime(item, "%Y%m%d:%H%M").replace(tzinfo=tz)
                      .astimezone(ET) for item in (opening, closing))
        if end <= start:
            raise ValueError("Invalid broker session hours")
        if end.date() == now.astimezone(ET).date():
            spans.append((start, end))
    return max(spans, key=lambda span: span[1]) if spans else None


def placement_window(session, contracts, clock):
    spans = [session_span(session.details(contract), clock()) for contract in contracts]
    if not spans or any(span is None for span in spans):
        raise ValueError("No regular session today for every selected contract")
    start = max(max(begin, end - timedelta(minutes=40)) for begin, end in spans)
    end = min(close - timedelta(minutes=5) for _, close in spans)
    target = max(start, min(close - timedelta(minutes=20) for _, close in spans))
    return start, target, end


def wait_window(session, contracts, *, wait=False, clock=None):
    clock = clock or now_et
    start, target, end = placement_window(session, contracts, clock)
    deadline = monotonic() + session.auto_config["session_wait_seconds"]
    while True:
        session.auto_guard()
        now = clock()
        if start <= now <= end and (not wait or now >= target):
            return
        if not wait or now > end or start > end or monotonic() >= deadline:
            raise ValueError("Outside the common regular-session placement window")
        if not session.ib.isConnected():
            raise ValueError("Paper broker disconnected while waiting for the placement window")
        session.ib.sleep(min(15, (target - now).total_seconds()))


def placement_stage(orders):
    return max((row["stage"] for row in orders if not row.get("pricing_rejected")), default=0)


def record_rejection(row, ticket, result):
    if (result["Status"] not in {"Cancelled", "ApiCancelled", "Inactive", "Error"}
            or Decimal(str(result["Filled"])) != 0 or row["filled"]
            or result["OrderRef"] != row["ref"] or result["LocalSymbol"] != ticket["local_symbol"]
            or result["Action"] != row["side"] or Decimal(str(result["Quantity"])) != row["qty"]):
        return
    error = result.get("ErrorText", "")
    row.update(terminal=True, rejected=True, broker_status=result["Status"], error=error,
               pricing_rejected=bool(re.search(r"\bError 110\b", error)))


def recover_rejected_orders(batches, runs):
    results = {}
    for batch in batches:
        orders = []
        for leg in batch["legs"]:
            for order in leg["orders"]:
                orders.append(order)
                if order["terminal"]:
                    continue
                day = order["date"]
                if day not in results:
                    audit = runs / day / "ibkr_paper.jsonl"
                    results[day] = {}
                    if audit.is_file():
                        for line in audit.read_text(encoding="utf-8").splitlines():
                            event = json.loads(line)
                            if event.get("event") == "submit_result":
                                results[day][event["OrderRef"]] = event
                if order["ref"] in results[day]:
                    record_rejection(order, leg["ticket"], results[day][order["ref"]])
        if orders and all(row.get("pricing_rejected") for row in orders):
            batch["done"] = True


def next_orders(batch):
    """Return (leg, stage, signed direction multiplier, count) for the next DAY."""
    legs = batch["legs"]
    attempted = placement_stage(row for leg in legs for row in leg["orders"])
    residuals = []
    for leg in legs:
        filled = sum(row["filled"] for row in leg["orders"] if row["stage"] <= 2)
        residuals.append((leg, filled, leg["ticket"]["qty"] - filled))
    if attempted < 2 and not batch.get("flatten_for_main"):
        return [(leg, attempted + 1, 1, left) for leg, _, left in residuals if left]
    if batch["entry"]:
        if not batch.get("flatten_for_main") and all(left == 0 for _, _, left in residuals):
            return []
        return [(leg, 3, -1, filled) for leg, filled, _ in residuals if filled]
    return [(leg, 3, 1, left) for leg, _, left in residuals if left]


def atomic_json(path, value):
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


class Ledger:
    def __init__(self, session, path, *, trader):
        self.session = session
        self.trader = trader
        self.path = path
        self.day = now_et().date().isoformat()
        self.batches = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        recover_rejected_orders(self.batches, session.path.parent.parent)

    def save(self):
        atomic_json(self.path, self.batches)

    def positions(self, book=None):
        result = Counter()
        for batch in self.batches:
            if book and batch["book"] != book:
                continue
            for leg in batch["legs"]:
                ticket = leg["ticket"]
                for row in leg["orders"]:
                    result[ticket["local_symbol"]] += self.trader.signed(row["side"], row["filled"])
        return Counter({symbol: qty for symbol, qty in result.items() if qty})

    def refresh(self):
        session, trader = self.session, self.trader
        session.auto_guard()
        working, completed = session.open_orders(), session.completed()
        executions = session.executions()
        positions = session.positions()
        self.broker_state = working, completed, executions, positions
        actual = Counter()
        for pos in positions:
            actual[pos.contract.localSymbol] += trader.D(pos.position)
        actual = Counter({symbol: qty for symbol, qty in actual.items() if qty})
        known = {}
        for batch in self.batches:
            for leg in batch["legs"]:
                for row in leg["orders"]:
                    ref = row["ref"]
                    if ref in known:
                        raise ValueError(f"Duplicate ledger orderRef {ref}")
                    known[ref] = (leg, row)
        seen = set()
        traded = Counter()
        for fill in executions:
            ex = fill.execution
            ref = session.references(ex)
            if ref not in known or ex.execId in seen:
                continue
            seen.add(ex.execId)
            leg, row = known[ref]
            qty = trader.D(ex.shares)
            if (fill.contract.localSymbol != leg["ticket"]["local_symbol"]
                    or trader.mapping.signed_side(ex.side) != row["side"]
                    or qty <= 0 or qty != int(qty)):
                raise ValueError(f"{ref}: execution contradicts the ledger")
            traded[ref] += int(qty)
        open_by_ref = {}
        observed = set()
        for trade in [*completed, *working]:
            ref = session.references(trade.order)
            if ref not in known:
                if trade in working and trade.orderStatus.status not in trader.TERMINAL:
                    raise ValueError("Untracked active account order")
                continue
            observed.add(ref)
            leg, row = known[ref]
            order, status = trade.order, trade.orderStatus
            if row.get("rejected"):
                if (status.status not in {"Cancelled", "ApiCancelled", "Inactive", "Error"}
                        or trade.contract.localSymbol != leg["ticket"]["local_symbol"]
                        or order.action != row["side"] or trader.D(status.filled)):
                    raise ValueError(f"{ref}: broker contradicts the recorded rejection")
                continue
            if row.get("legacy_filled"):
                # Amendment 1 used historical manual GTC orders. Completed
                # API records can omit quantities, which the seed verifies
                # separately from executions and closing positions.
                if (status.status != "Filled" or trade.contract.localSymbol != leg["ticket"]["local_symbol"]
                        or order.action != row["side"]
                        or (row["perm_id"] and str(order.permId) != row["perm_id"])
                        or trader.D(order.totalQuantity) not in {0, row["qty"]}):
                    raise ValueError(f"{ref}: broker order contradicts the seeded Amendment 1 fill")
                continue
            if (trade.contract.localSymbol != leg["ticket"]["local_symbol"] or order.action != row["side"]
                    or order.orderType != "LMT" or order.tif != "DAY"
                    or trader.D(order.totalQuantity) != row["qty"]):
                raise ValueError(f"{ref}: broker order contradicts the ledger")
            if status.status == "Inactive":
                raise ValueError(f"{ref}: broker order is inactive")
            reported = trader.D(status.filled)
            if reported < 0 or reported != int(reported):
                raise ValueError(f"{ref}: invalid broker filled quantity")
            row["filled"] = max(row["filled"], int(reported), traded[ref])
            if status.status == "Filled" and row["filled"] != row["qty"]:
                raise ValueError(f"{ref}: missing full-fill quantity")
            if status.status in TERMINAL:
                row["terminal"] = True
            else:
                if row["terminal"]:
                    raise ValueError(f"{ref}: terminal ledger order is active at the broker")
                open_by_ref[ref] = trade
        for ref, (_, row) in known.items():
            if row.get("rejected") and traded[ref]:
                raise ValueError(f"{ref}: execution found for an immediately rejected order")
            row["filled"] = max(row["filled"], traded[ref])
            if row["filled"] > row["qty"]:
                raise ValueError(f"{ref}: excess fill quantity")
            if row["filled"] == row["qty"]:
                row["terminal"] = True
            if not row["terminal"] and ref not in observed:
                raise ValueError(f"{ref}: broker status unknown after submission intent")
        expected = self.positions()
        if actual != expected:
            session.log("position_residual", expected=dict(expected), actual=dict(actual))
            raise ValueError("Broker positions differ from the execution ledger")
        self.save()
        refs = {session.references(trade.order) for trade in [*working, *completed]}
        refs.update(session.references(fill.execution) for fill in executions)
        return open_by_ref, refs

    def new_batch(self, path):
        session, trader = self.session, self.trader
        book = path.parent.name
        if book not in BOOKS or path.resolve() != (session.path.parent / book / "order_ticket.csv").resolve():
            raise ValueError("Auto requires the canonical ticket file in today's run directory")
        tickets = [trader.checked_ticket(row) for row in trader.read_csv(path, trader.TICKETS)]
        if not tickets:
            return None
        if any(ticket["run_date"] != self.day or ticket["version"] != book for ticket in tickets):
            raise ValueError("Auto requires today's tickets for the matching traded book")
        if any(ticket["pair"] != "CBCSC" for ticket in tickets):
            raise ValueError("Automation is scoped to the CB/CSC pair")
        reasons = {ticket["reason"] for ticket in tickets}
        if len(reasons) != 1 or not reasons <= {"entry", "exit", "stop", "time_exit", "roll", "precedence"}:
            raise ValueError("A placement batch must represent one supported signal action")
        if any(ticket["reason"] == "entry"
               and date.fromisoformat(ticket["signal_bar_date"]) != date.fromisoformat(self.day) - timedelta(days=1)
               for ticket in tickets):
            raise ValueError("Auto refuses stale entry signals")
        refs = {ticket["ticket_id"] for ticket in tickets}
        if len(refs) != len(tickets):
            raise ValueError("Duplicate input ticket IDs")
        if any(leg["ticket"]["ticket_id"] in refs for batch in self.batches for leg in batch["legs"]):
            session.log("duplicate_batch", book=book)
            return None
        if self.positions(next(other for other in BOOKS if other != book)):
            raise ValueError("The other traded book still holds a position")
        snapshot = trader.read_csv(path.with_name("positions_input.csv"), trader.mapping.POSITIONS)
        wanted = {}
        for row in snapshot:
            if row["as_of"] != self.day or row["local_symbol"] in wanted:
                raise ValueError("Invalid dated book position snapshot")
            wanted[row["local_symbol"]] = trader.D(row["qty"])
        if {symbol: qty for symbol, qty in wanted.items() if qty} != self.positions(book):
            raise ValueError("Ledger positions differ from the book position snapshot")
        trader.check_positions(session, path, tickets, session.positions(), [], [])
        entry = all(ticket["reason"] == "entry" for ticket in tickets)
        if entry and {ticket["leg"] for ticket in tickets} != {"a", "b"}:
            raise ValueError("Entry requires both spread legs")
        return {"book": book, "entry": entry, "date": self.day, "done": False,
                "legs": [{"ticket": {**ticket, "limit": str(ticket["limit"]),
                                     "point_value": str(ticket["point_value"]),
                                     "magnifier": str(ticket["magnifier"]),
                                     "strategy_tick": str(ticket["strategy_tick"])}, "orders": []}
                         for ticket in tickets]}

    def outstanding(self):
        return [batch for batch in self.batches if not batch["done"]]

    def settle(self, batch):
        orders = [row for leg in batch["legs"] for row in leg["orders"]]
        if any(not row["terminal"] for row in orders):
            return
        stage = placement_stage(orders)
        if (batch["entry"] and (stage >= 2 or batch.get("flatten_for_main"))
                and not batch.get("not_established_logged")
                and (batch.get("flatten_for_main") or any(
                    sum(row["filled"] for row in leg["orders"] if row["stage"] <= 2) != leg["ticket"]["qty"]
                    for leg in batch["legs"]
                ))):
            self.session.log("entry_outcome", book=batch["book"], outcome="position not established")
            batch["not_established_logged"] = True
        if stage == 3:
            if any(sum(row["filled"] for row in leg["orders"] if row["stage"] == 3) != qty
                   for leg, _, _, qty in next_orders(batch)):
                raise ValueError("Follow-up order left residual exposure")
            batch["done"] = True
        elif orders and not next_orders(batch):
            batch["done"] = True
        self.save()

    def price_orders(self, batch, prepared, contracts):
        session, trader = self.session, self.trader
        amendment = self.day >= QUOTE_FALLBACK_START
        _, _, end = placement_window(session, contracts, now_et)
        cutoff = end - timedelta(minutes=5)
        prices = [None] * len(prepared)
        while True:
            started = now_et()
            if amendment and started >= cutoff:
                break
            for index, (_, ticket, contract, tick, _, stage) in enumerate(prepared):
                remaining = (cutoff - now_et()).total_seconds()
                try:
                    if amendment and remaining <= 0:
                        raise TimeoutError("Two-sided quote retry cutoff reached")
                    bid, ask, _ = session.quote(contract, live=True, seconds=remaining if amendment else None)
                    if not bid or not ask or bid > ask:
                        raise TimeoutError("No usable two-sided quote")
                except TimeoutError:
                    if not amendment:
                        raise
                    continue
                if stage == 3 and not batch["entry"]:
                    buy = ticket["side"] == "BUY"
                    limit = ((ask if buy else bid) / tick).quantize(
                        Decimal(1), rounding=ROUND_CEILING if buy else ROUND_FLOOR) * tick
                else:
                    limit = trader.tick_round((bid + ask) / 2, tick, side=ticket["side"])
                if limit <= 0:
                    raise ValueError("Auto limit must be positive")
                prices[index] = (limit, monotonic(), None)
            if amendment:
                prices = [item if item and monotonic() - item[1] <= QUOTE_RETRY_SECONDS
                          else None for item in prices]
            if all(prices):
                return prices
            retry = min(started + timedelta(seconds=QUOTE_RETRY_SECONDS), cutoff)
            delay = (retry - now_et()).total_seconds()
            if now_et() >= cutoff:
                break
            session.log("quote_retry", retry_at=retry.isoformat())
            if delay > 0:
                session.auto_guard()
                session.ib.sleep(delay)
        for index, (_, ticket, contract, tick, ref, _) in enumerate(prepared):
            if (prices[index] is not None
                    and monotonic() - prices[index][1] <= QUOTE_RETRY_SECONDS):
                continue
            last, stamp = session.delayed_last(contract)
            reference = trader.price(ticket["ref_price"])
            if last is not None:
                value, source = last, "delayed last trade"
            elif reference is not None:
                value, source = reference, "ticket reference close"
            else:
                raise ValueError(f"{ref}: no usable quote or fallback price for spread")
            try:
                limit = trader.tick_round(value, tick, side=ticket["side"])
            except ValueError as error:
                raise ValueError(f"{ref}: invalid {source} for spread pricing: {error}") from error
            prices[index] = (limit, monotonic(), (source, stamp or ticket["signal_bar_date"]))
        return prices

    def execute(self, batch, *, wait=False):
        session, trader = self.session, self.trader
        existing = [row for leg in batch["legs"] for row in leg["orders"]]
        if any(row["date"] == self.day for row in existing):
            session.log("duplicate_batch", book=batch["book"])
            return
        open_refs = [row["ref"] for row in existing if not row["terminal"]]
        if open_refs:
            # DAY normally expires at the exchange. Explicitly clear any
            # tracked carryover still reported active before any replacement.
            contracts = [
                session.ib.contract_factory(secType="FUT", localSymbol=leg["ticket"]["local_symbol"],
                                            exchange=leg["ticket"]["exchange"], currency="USD")
                for leg in batch["legs"]
            ]
            wait_window(session, contracts, wait=wait)
            for ref in open_refs:
                working, _ = self.refresh()
                if target := working.get(ref):
                    wait_window(session, contracts)
                    session.log("cancel_carried_day_order", ref=ref)
                    session.cancel(target, list(working.values()))
            self.refresh()
            if any(not row["terminal"] for row in existing):
                raise ValueError("Previous DAY orders lack a terminal broker status")
        checks = next_orders(batch)
        if not checks:
            self.settle(batch)
            return
        prepared = []
        for leg, stage, direction, quantity in checks:
            source = leg["ticket"]
            side = source["side"] if direction == 1 else ("SELL" if source["side"] == "BUY" else "BUY")
            staged_qty = trader.checked_ticket(dict(source, run_date=self.day, qty=quantity,
                                                    side=side, order_type="LMT", tif="DAY", at_mid=True))
            contract, tick = session.qualify_contract(staged_qty)
            ref = source["ticket_id"] + {1: "", 2: "-R1", 3: "-F1"}[stage]
            if any(row["ref"] == ref for row in leg["orders"]):
                ref += "-" + self.day.replace("-", "")
            prepared.append((leg, staged_qty, contract, tick, ref, stage))
        window_contracts = [item[2] for item in prepared]
        if len({item.localSymbol for item in window_contracts}) == 1:
            configured = [leg["ticket"] for leg in batch["legs"]]
            symbols = {ticket["local_symbol"] for ticket in configured}
            if len(symbols) == 1:
                signal = session.path.parent / batch["book"] / "signal_log.csv"
                row, = trader.read_csv(signal, ["contract_a", "contract_b"])
                symbols.update((row["contract_a"], row["contract_b"]))
            for symbol in symbols - {window_contracts[0].localSymbol, ""}:
                window_contracts.append(session.ib.contract_factory(
                    secType="FUT", localSymbol=symbol, exchange=configured[0]["exchange"], currency="USD"))
        wait_window(session, window_contracts, wait=wait)
        _, broker_refs = self.refresh()
        if next_orders(batch) != checks:
            raise ValueError("Fills changed while awaiting the regular-session window")
        for _, _, _, _, ref, _ in prepared:
            if ref in broker_refs or ref in session.intents():
                raise ValueError(f"{ref}: duplicate broker or submission intent")
        prices = self.price_orders(batch, prepared, window_contracts)
        _, latest_refs = self.refresh()
        if next_orders(batch) != checks or any(item[3] in latest_refs for item in prepared):
            raise ValueError("Broker state changed during spread pricing")
        wait_window(session, window_contracts)
        freshness = 3 * session.auto_config["quote_timeout_seconds"]
        if self.day >= QUOTE_FALLBACK_START:
            freshness += QUOTE_RETRY_SECONDS
        if any(not fallback and monotonic() - quoted_at > freshness
               for _, quoted_at, fallback in prices):
            raise TimeoutError("Spread quote expired during broker-state verification")
        if batch not in self.batches:
            self.batches.append(batch)
        for (leg, ticket, contract, _, ref, stage), (limit, _, fallback) in zip(prepared, prices):
            wait_window(session, window_contracts)
            row = dict(ref=ref, stage=stage, date=self.day, qty=ticket["qty"],
                       side=ticket["side"], filled=0, terminal=False)
            issued = session.path.parent / "auto_order_tickets.csv"
            execution_ticket = {**ticket, "ticket_id": ref, "limit_price": limit}
            fields = [*trader.TICKETS, "limit_price", "tif"]
            include_header = not issued.exists()
            with issued.open("a", encoding="utf-8", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
                if include_header:
                    writer.writeheader()
                writer.writerow(execution_ticket)
            leg["orders"].append(row)
            self.save()
            session.auto_guard()
            if fallback:
                session.log("quote fallback", ref=ref, source=fallback[0], quote_date=fallback[1], limit=limit)
            session.log("auto_order", book=batch["book"], stage=stage, ref=ref, limit=limit)
            def remember_result(result):
                record_rejection(row, ticket, result)
                if row.get("rejected"):
                    recover_rejected_orders(self.batches, session.path.parent.parent)
                    self.save()

            session.submit(ticket, contract, ticket["qty"], limit, ref, on_result=remember_result)
        self.refresh()


def recovery_window(session, trader, runs):
    for candidate in sorted(runs.iterdir(), reverse=True):
        signal = candidate / "main/signal_log.csv"
        if candidate.name < session.path.parent.name and (candidate / "run_summary.md").is_file() and signal.is_file():
            row, = trader.read_csv(signal, ["contract_a", "contract_b"])
            symbols = (row["contract_a"], row["contract_b"])
            if all(trader.ROOT.fullmatch(symbol) and trader.ROOT.fullmatch(symbol)[1] == root
                   for symbol, root in zip(symbols, ("CB", "CSC"))):
                break
    else:
        raise ValueError("No prior completed CB/CSC signal for recovery session hours")
    contracts = [session.ib.contract_factory(secType="FUT", localSymbol=symbol, exchange="CME", currency="USD")
                 for symbol in symbols]
    start, _, end = placement_window(session, contracts, now_et)
    if start > end or now_et() >= start:
        raise ValueError("Premarket recovery requires time before the placement window opens")
    session.log("premarket_recovery_deadline", contracts=symbols, window_start=start.isoformat())
    print(int(start.timestamp() * 1000))


def run(session, trader, path=None):
    _, runs, _ = settings()
    if session.args.command == "recovery-window":
        recovery_window(session, trader, runs)
        return
    path_to_ledger = runs.parent / "execution_ledger.json"
    if not path_to_ledger.exists() and any(runs.glob("*/auto_order_tickets.csv")):
        raise ValueError("Execution ledger is missing for existing automated tickets")
    ledger = Ledger(session, path_to_ledger, trader=trader)
    args = session.args
    if path and (args.command != "place" or path.parent.name not in BOOKS
                 or path.resolve() != (session.path.parent / path.parent.name / "order_ticket.csv").resolve()):
        raise ValueError("Auto requires today's canonical placement tickets")
    active, _ = ledger.refresh()
    if args.command == "export":
        trader.export(session, session.path.parent, broker_state=ledger.broker_state)
        for batch in ledger.outstanding():
            ledger.settle(batch)
        if args.closing and active:
            raise ValueError("Active DAY orders remain at the closing export")
        return
    if args.command == "cancel":
        target = active.get(args.ticket_id)
        todays = {row["ref"] for batch in ledger.outstanding() for leg in batch["legs"]
                  for row in leg["orders"] if row["date"] == ledger.day}
        if target is None or args.ticket_id not in todays:
            raise ValueError("Cancel requires an active ledger order issued today")
        wait_window(session, [target.contract])
        session.cancel(target, list(active.values()))
        ledger.refresh()
        return
    batches = ledger.outstanding()
    for batch in batches:
        ledger.settle(batch)
    batches = ledger.outstanding()
    if len(batches) > 1:
        raise ValueError("Multiple outstanding batches require review")
    if batches:
        batch, = batches
        stage = placement_stage(row for leg in batch["legs"] for row in leg["orders"])
        if getattr(args, "ticket_id", None):
            if args.ticket_id not in {leg["ticket"]["ticket_id"] for leg in batch["legs"]}:
                raise ValueError("Ticket ID does not match the outstanding amendment batch")
        if stage == 3:
            session.log("follow_up_pending", book=batch["book"])
            return
        if args.command == "requote" and stage != 1 or args.command == "flatten" and stage != 2:
            raise ValueError("Requested action does not match the amendment stage")
        if args.command == "place" and not args.scheduled:
            if any(row["date"] == ledger.day for leg in batch["legs"] for row in leg["orders"]):
                session.log("duplicate_batch", book=batch["book"])
                return
            raise ValueError("An amendment batch is already pending")
        if args.scheduled and batch["book"] == "diag_d1" and batch["entry"]:
            main, = trader.read_csv(session.path.parent / "main/signal_log.csv",
                                    ["run_date", "main_has_priority"])
            if main["run_date"] != ledger.day:
                raise ValueError("Missing today's main precedence signal")
            if main["main_has_priority"] == "True":
                batch["flatten_for_main"] = True
                session.log("main_priority", outcome="suspend outstanding diagnostic entry")
        ledger.execute(batch, wait=args.scheduled)
        return
    if args.command != "place":
        raise ValueError("No outstanding amendment batch")
    paths = [path] if path else [session.path.parent / book / "order_ticket.csv" for book in BOOKS]
    for source in paths:
        batch = ledger.new_batch(source)
        if batch:
            ledger.execute(batch, wait=args.scheduled)
            return
    session.log("no_placement")
