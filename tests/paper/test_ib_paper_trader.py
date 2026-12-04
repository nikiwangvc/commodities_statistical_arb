"""Fake client tests for paper commands and offline reconciliation."""

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from scripts.paper import diagnostic_flatten
from scripts.paper import ibkr_mapping as mapping
from scripts.paper import ib_paper_trader as trader
from scripts.paper import reconcile_ibkr as recon


ACCOUNT = "DU9999999"
REF = "DIAG-20261125-CBCSC-A-CBF7"
DAY = "2026-11-25"
FIXTURES = Path(__file__).with_name("fixtures")
ZONE = ZoneInfo("America/New_York")


class FakeIB:
    order_factory = staticmethod(NS)

    def __init__(self):
        self.accounts = [ACCOUNT]
        self.connected = self.disconnected = False
        self.orders, self.completed, self.executions, self.positions, self.submitted = [], [], [], [], []
        self.cancelled = []
        self.quote = NS(bid=134.975, ask=135.05, last=135.0)
        self.tick = 0.025
        self.magnifier = 100
        self.multiplier = 20000
        self.equity = "9739954"

    @staticmethod
    def contract_factory(**fields):
        return NS(**fields, conId=123, lastTradeDateOrContractMonth="202702", multiplier="20000")

    def connect(self, host, port, *, clientId):
        self.connected = True
        self.client_id = clientId

    def managedAccounts(self):
        return self.accounts

    def disconnect(self):
        self.disconnected = True

    def reqAllOpenOrders(self):
        return list(self.orders)

    def bind_manual_order(self, perm_id):
        for trade in self.orders:
            if not trade.order.orderId:
                trade.order.orderId = -20
                trade.order.clientId = 0
        return list(self.orders)

    def reqCompletedOrders(self, apiOnly):
        return list(self.completed)

    def reqExecutions(self):
        return list(self.executions)

    def reqPositions(self):
        return list(self.positions)

    def accountSummary(self):
        return [NS(tag="NetLiquidation", currency="USD", value=self.equity, account=ACCOUNT)]

    def qualifyContracts(self, contract):
        return [contract]

    def reqContractDetails(self, contract):
        dairy = contract.localSymbol.startswith("CSC")
        detail = NS(multiplier=20000 if dairy else self.multiplier)
        return [NS(contract=detail, priceMagnifier=1 if dairy else self.magnifier,
                   minTick=0.001 if dairy else self.tick)]

    def reqTickers(self, contract):
        return [self.quote if not contract.localSymbol.startswith("CSC") else NS(bid=1.556, ask=1.559, last=1.558)]

    def reqMarketDataType(self, data_type):
        self.market_data_type = data_type

    def placeOrder(self, contract, order):
        order.orderId, order.permId, order.clientId = 100 + len(self.submitted), 800, self.client_id
        result = self.trade(contract, order)
        self.submitted.append(result)
        self.orders.append(result)
        return result

    def cancelOrder(self, order):
        result = next(trade for trade in self.orders if trade.order is order)
        result.orderStatus.status = "Cancelled"
        result.orderStatus.remaining = 0
        self.cancelled.append(result)
        self.orders.remove(result)
        self.completed.append(result)
        return result

    @staticmethod
    def trade(contract, order, *, filled=0, status="Submitted"):
        return NS(contract=contract, order=order, orderStatus=NS(
            status=status, filled=filled, remaining=order.totalQuantity - filled, whyHeld=""), log=[])


class TraderTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)
        self.ticket_path = self.run_dir / "order_ticket.csv"
        self.ib = FakeIB()
        self.ticket = dict(zip(recon.TICKETS, (
            REF, DAY, "diag_d1", "CBCSC", "a", "CBF7", "CME", "USD", 200, "BUY", 1,
            "LMT", 135.013, "entry", "2026-11-24",
        )))
        mapping.write_csv(self.run_dir / "positions_input.csv", mapping.POSITIONS, [])
        self.write_tickets()

    def write_tickets(self, *extra):
        mapping.write_csv(self.ticket_path, recon.TICKETS, [self.ticket, *extra])
        signal = dict(version="diag_d1", run_date=DAY, pair="CBCSC", action="initial_sync", contract_a="CBF7",
                      contract_b="CSCF7", current_qty_a=0, current_qty_b=0, target_qty_a=1,
                      target_qty_b=-2 if extra else 0)
        mapping.write_csv(self.run_dir / "signal_log.csv", signal, [signal])

    def invoke(self, command, *args, answer="yes", code=0):
        location = ("--run-dir", str(self.run_dir)) if command in {"export", "cancel", "flatten"} else (
            "--tickets", str(self.ticket_path))
        messages = StringIO()
        with redirect_stderr(messages), redirect_stdout(messages):
            result = trader.main([command, *location, *args], client_factory=lambda: self.ib,
                                 input_fn=lambda _: answer)
        output = messages.getvalue()
        self.assertEqual(result, code, output)
        self.assertNotIn(ACCOUNT, output)
        return output

    def add_order(self, ref=REF, *, order_id=8, perm_id=23, filled=0, csc=False):
        order = NS(orderRef=ref, orderId=order_id, permId=perm_id, clientId=77, action="SELL" if csc else "BUY",
                   orderType="LMT", totalQuantity=2 if csc else 1, tif="GTC")
        contract = self.ib.contract_factory(localSymbol="CSCF7" if csc else "CBF7", exchange="CME", currency="USD")
        result = self.ib.trade(contract, order, filled=filled)
        self.ib.orders.append(result)
        return result

    @staticmethod
    def fill(contract, *, ref, perm_id, order_id, qty, side, amount, fee, exec_id="E1", moment=None):
        execution = NS(orderRef=ref, orderId=order_id, permId=perm_id, execId=exec_id, shares=qty, side=side,
                       price=amount, time=moment or datetime(2026, 11, 25, 19, tzinfo=timezone.utc))
        return NS(contract=contract, execution=execution,
                  commissionReport=NS(execId=exec_id, commission=fee, currency="USD"))

    def manual_map(self, ref=REF, order_id="", perm_id=23):
        path = self.run_dir / "manual_order_map.csv"
        cols = "ticket_id ib_order_id perm_id".split()
        mapping.write_csv(path, cols, [dict(zip(cols, (ref, order_id, perm_id)))])
        return ("--manual-map", str(path))

    def flatten_setup(self, *, filled=0):
        trade = self.add_order(ref="", order_id=0, perm_id=trader.CB_PERM_ID, filled=filled)
        self.ib.positions = [NS(contract=NS(localSymbol="CSCF7"), position=-2)]
        return trade, self.manual_map(perm_id=trader.CB_PERM_ID)

    def test_flatten_cancels_then_buys_two_at_rounded_mid(self):
        target, args = self.flatten_setup()
        output = self.invoke("flatten", "--preview", "--client-id", "0", *args)
        self.assertIn("BUY 2 CSCF7 LMT 1.557 DAY", output)
        self.assertEqual(self.ib.cancelled, [])
        self.invoke("flatten", "--yes", "--client-id", "0", *args, answer="no", code=2)
        self.assertEqual(self.ib.cancelled, [])
        self.invoke("flatten", "--yes", "--client-id", "0", *args)
        self.assertEqual(self.ib.cancelled, [target])
        trade, = self.ib.submitted
        self.assertEqual(trade.contract.localSymbol, "CSCF7")
        self.assertEqual((trade.order.action, trade.order.totalQuantity, trade.order.lmtPrice,
                          trade.order.tif, trade.order.orderRef),
                         ("BUY", 2, 1.557, "DAY", trader.FLAT_REF))
        log = [json.loads(line) for line in (self.run_dir / "ibkr_paper.jsonl").read_text().splitlines()]
        quotes = [row for row in log if row["event"] == "flatten_quote"]
        self.assertEqual(quotes[-1]["mid"], "1.5575")
        self.assertTrue(quotes[-1]["time"])
        self.assertLess([row["event"] for row in log].index("cancel_result"),
                        [row["event"] for row in log].index("submit_intent"))
        self.assertTrue((self.run_dir / trader.FLAT_TICKET).exists())

    def test_flatten_preview_falls_back_to_delayed_data(self):
        _, args = self.flatten_setup()
        requests = []

        class NotSubscribed(Exception):
            code = 354

        def snapshot(contract):
            requests.append(self.ib.market_data_type)
            if self.ib.market_data_type == 1:
                raise NotSubscribed("API error 354")
            return [NS(bid=1.556, ask=1.559, last=1.558, marketDataType=3,
                       time="2026-11-30T19:08:00+00:00")]

        self.ib.reqTickers = snapshot
        output = self.invoke("flatten", "--preview", "--client-id", "0", *args)
        self.assertIn("BUY 2 CSCF7 LMT 1.557 DAY", output)
        self.assertEqual(requests, [1, 3])
        self.assertEqual(self.ib.submitted, [])
        self.assertEqual(self.ib.cancelled, [])
        log = [json.loads(line) for line in (self.run_dir / "ibkr_paper.jsonl").read_text().splitlines()]
        quote, = [row for row in log if row.get("outcome") == "delayed quote used"]
        self.assertEqual(quote["quote_timestamp"], "2026-11-30T19:08:00+00:00")

    def test_flatten_reconciliation_confirms_broker_is_flat(self):
        _, args = self.flatten_setup()
        self.invoke("flatten", "--yes", "--client-id", "0", *args)
        trade, = self.ib.submitted
        self.ib.orders.remove(trade)
        self.ib.completed.append(trade)
        trade.orderStatus.status = "Filled"
        trade.orderStatus.filled = 2
        self.ib.executions.append(self.fill(trade.contract, ref=trader.FLAT_REF, perm_id=800,
                                            order_id=100, qty=2, side="BOT", amount=1.557, fee=5.92))
        self.ib.positions.clear()
        with patch.object(trader, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 11, 30, 20, tzinfo=timezone.utc)
            self.invoke("export", *args)
        report = diagnostic_flatten.reconcile(self.run_dir)
        self.assertEqual(report["outcome"], "spread position not established due to CB liquidity")
        self.assertEqual(report["actual"], {"CBF7": 0, "CSCF7": 0})
        self.assertFalse(report["issues"])

    def test_flatten_refuses_full_or_partial_cb_fill(self):
        for qty in (1, Decimal("0.5")):
            with self.subTest(qty=qty):
                self.ib.orders.clear()
                _, args = self.flatten_setup(filled=qty)
                output = self.invoke("flatten", "--yes", "--client-id", "0", *args, code=2)
                self.assertIn("CB has a fill", output)
                self.assertIn("ask Pu", output)
                self.assertFalse(self.ib.cancelled or self.ib.submitted)

    def test_flatten_refuses_cb_fill_during_cancel(self):
        target, args = self.flatten_setup()
        original = self.ib.cancelOrder

        def race(order):
            trade = original(order)
            trade.orderStatus.filled = 1
            return trade

        self.ib.cancelOrder = race
        self.assertIn("CB has a fill", self.invoke("flatten", "--yes", "--client-id", "0", *args, code=2))
        self.assertEqual(self.ib.cancelled, [target])
        self.assertFalse(self.ib.submitted)

    def test_amendment_cb_cannot_be_requoted_again(self):
        _, args = self.flatten_setup()
        output = self.invoke("requote", "--ticket-id", REF, "--mid", "--yes", "--client-id", "0",
                             *args, code=2)
        self.assertIn("already used its one requote", output)
        self.assertFalse(self.ib.cancelled or self.ib.submitted)

    def test_flatten_refuses_already_flat(self):
        _, args = self.flatten_setup()
        self.ib.positions.clear()
        self.assertIn("exactly -2", self.invoke("flatten", "--yes", "--client-id", "0", *args, code=2))
        self.assertFalse(self.ib.cancelled or self.ib.submitted)

    def test_flatten_refuses_existing_flat_order(self):
        _, args = self.flatten_setup()
        trade = self.add_order(ref=trader.FLAT_REF, csc=True)
        self.ib.completed.append(trade)
        self.ib.orders.remove(trade)
        self.assertIn("already exists", self.invoke("flatten", "--yes", "--client-id", "0", *args, code=2))
        self.assertFalse(self.ib.cancelled or self.ib.submitted)

    def test_refuses_live_ports_before_connect(self):
        for port in ("7496", "4001", "1234"):
            with self.subTest(port=port):
                self.invoke("preview", "--port", port, code=2)
                self.assertFalse(self.ib.connected)

    def test_refuses_non_du_and_disconnects(self):
        self.ib.accounts.append("U9876543")
        self.assertIn("DU prefix", self.invoke("preview", code=2))
        self.assertTrue(self.ib.disconnected)

    def test_preview_and_tick_rounding(self):
        output = self.invoke("preview")
        self.assertIn("135.025", output)
        self.assertIn("134.975 / 135.05", output)
        self.assertEqual(self.ib.submitted, [])
        self.assertEqual(trader.tick_round(Decimal("1.5585"), Decimal("0.001")), Decimal("1.559"))

    def test_manual_place_uses_snapshot_after_preview_stream_succeeds(self):
        self.write_tickets(dict(self.ticket, ticket_id="DIAG-20261125-CBCSC-B-CSCF7", leg="b",
                                local_symbol="CSCF7", multiplier=20000, side="SELL", qty=2, ref_price=1.561))
        usable_stream = True
        csc = NS(bid=1.558, ask=1.563, last=1.561, marketDataType=3)

        def quote(contract, seconds, data_type):
            if data_type == 1 or (contract.localSymbol == "CSCF7" and not usable_stream):
                raise TimeoutError("No new two-sided ticks")
            return csc if contract.localSymbol == "CSCF7" else NS(
                bid=132.725, ask=136.15, last=135.0, marketDataType=3)

        self.ib.fresh_quote = quote
        self.assertIn("1.558 / 1.563 / 1.561", self.invoke("preview"))
        usable_stream = False
        self.assertIn("neither live nor delayed quote arrived", self.invoke("place", "--yes", code=2))
        self.assertEqual(self.ib.submitted, [])

        snapshots = []

        def delayed_snapshot(contract, seconds):
            snapshots.append(contract.localSymbol)
            return csc

        self.ib.delayed_snapshot = delayed_snapshot
        self.invoke("place", "--yes")
        self.assertEqual(snapshots, ["CSCF7", "CSCF7"])
        self.assertEqual([trade.contract.localSymbol for trade in self.ib.submitted], ["CBF7", "CSCF7"])

    def test_manual_confirmation_prices_all_legs_before_first_submission(self):
        self.write_tickets(dict(self.ticket, ticket_id="DIAG-20261125-CBCSC-B-CSCF7", leg="b",
                                local_symbol="CSCF7", multiplier=20000, side="SELL", qty=2, ref_price=1.561))
        csc_requests = []

        def quote(contract, seconds, data_type):
            if contract.localSymbol == "CBF7":
                return NS(bid=132.725, ask=136.15, last=135.0, marketDataType=1)
            csc_requests.append(data_type)
            if len(csc_requests) == 1:
                return NS(bid=1.558, ask=1.563, last=1.561, marketDataType=1)
            raise TimeoutError("Feed unavailable after confirmation")

        self.ib.fresh_quote = quote
        self.invoke("place", "--yes", code=2)
        self.assertEqual(csc_requests, [1, 1, 3])
        self.assertEqual(self.ib.submitted, [])

    def test_multiplier_and_displayed_tick(self):
        self.ib.quote = NS(bid=134.975, ask=135.05, last=135)
        self.ib.tick = 0.00025
        self.assertIn("135.025", self.invoke("preview"))
        self.ib.magnifier = 1
        self.assertIn("inconsistent multiplier", self.invoke("preview", code=2))
        self.ib.magnifier, self.ib.multiplier = 100, 200
        self.assertIn("inconsistent multiplier", self.invoke("preview", code=2))

    def test_place_requires_flag_and_confirmation(self):
        self.invoke("place", code=2)
        self.assertFalse(self.ib.connected)
        self.invoke("place", "--yes", answer="no", code=2)
        self.assertEqual(self.ib.submitted, [])
        self.invoke("place", "--yes")
        trade, = self.ib.submitted
        self.assertEqual((trade.order.orderRef, trade.order.lmtPrice, trade.order.tif), (REF, 135.025, "GTC"))
        self.ib.orders.clear()  # Local audit holds an ambiguous retry even after the order disappears.
        self.invoke("place", "--yes")
        self.assertEqual(len(self.ib.submitted), 1)

    def test_place_skips_live_ref_or_manual_map(self):
        trade = self.add_order()
        self.assertIn("True", self.invoke("place", "--yes"))
        trade.order.orderRef = ""
        self.assertIn("True", self.invoke("place", "--yes", *self.manual_map()))
        self.ib.orders.clear()
        self.ib.executions.append(self.fill(trade.contract, ref="", perm_id=23, order_id=8,
                                            qty=1, side="BOT", amount=135, fee=2))
        self.assertIn("True", self.invoke("place", "--yes", *self.manual_map(order_id=8, perm_id="")))
        self.assertEqual(self.ib.submitted, [])

    def test_refuses_shadow_test_limit_and_excess_lots(self):
        for fields, message in [
            (dict(version="shadow"), "Only main and diag_d1"),
            (dict(ticket_id="TEST-X"), "Invalid strategy ticket ID"),
            (dict(ref_price=350), "outside"),
            (dict(ref_price=13500), "outside"),
            (dict(qty=3), "lot limits"),
        ]:
            with self.subTest(fields=fields), patch.dict(self.ticket, fields):
                self.write_tickets()
                self.assertIn(message, self.invoke("place", "--yes", code=2))
        self.assertEqual(self.ib.submitted, [])

    def test_refuses_ticket_side_or_broker_position_mismatch(self):
        with patch.dict(self.ticket, side="SELL"):
            self.write_tickets()
            self.assertIn("deltas contradict", self.invoke("place", "--yes", code=2))
        self.write_tickets()
        self.ib.positions.append(NS(contract=NS(localSymbol="CBF7"), position=1))
        self.assertIn("positions differ", self.invoke("place", "--yes", code=2))

    def test_requote_partial_once_using_permid(self):
        ref = REF.replace("A-CBF7", "B-CSCF7")
        csc = dict(self.ticket, ticket_id=ref, leg="b", local_symbol="CSCF7", multiplier=20000,
                   side="SELL", qty=2, ref_price=1.558)
        self.write_tickets(csc)
        target = self.add_order("", order_id=0, filled=1, csc=True)
        self.ib.positions.append(NS(contract=target.contract, position=-1))
        self.ib.executions.append(self.fill(target.contract, ref="", perm_id=23, order_id=0, qty=1,
                                            side="SLD", amount=1.558, fee=2))
        args = ("--ticket-id", ref, "--mid", "--yes", "--client-id", "0", *self.manual_map(ref))
        self.invoke("requote", *args)
        replacement, = self.ib.submitted
        self.assertEqual(self.ib.cancelled, [target])
        self.assertEqual((replacement.order.orderRef, replacement.order.totalQuantity, replacement.order.lmtPrice),
                         (ref + "-R1", 1, 1.558))
        self.assertIn('"mid": "1.5575"', (self.run_dir / "ibkr_paper.jsonl").read_text())
        self.assertIn("already exists", self.invoke("requote", *args, code=2))

    def test_cancel_owned_order(self):
        order = self.add_order()
        self.invoke("cancel", "--ticket-id", REF, "--yes")
        self.assertEqual(self.ib.cancelled, [order])
        self.assertEqual(self.ib.submitted, [])

    def test_export_clean_reconciliation_with_manual_and_replacement_fills(self):
        historical = recon.read_csv(FIXTURES / "flex_trades.csv", [])
        manual = self.manual_map("PAPER-HIST-1", perm_id=501)
        for index, row in enumerate(historical):
            contract = self.ib.contract_factory(localSymbol=row["Symbol"], exchange="CME", currency="USD")
            ref = row["OrderReference"] if index else ""
            order = NS(orderId=int(row["OrderID"]), permId=501 + index, orderRef=ref,
                       totalQuantity=abs(int(row["Quantity"])), action=row["Buy/Sell"])
            trade = self.ib.trade(contract, order, status="Filled", filled=order.totalQuantity)
            self.ib.completed.append(trade)
            attrs = dict(ref=ref, perm_id=order.permId, order_id=order.orderId, side=order.action,
                         amount=row["TradePrice"], moment=mapping.parse_time(row["DateTime"]).replace(tzinfo=ZONE))
            qty = 1 if index == 0 else order.totalQuantity
            self.ib.executions.append(self.fill(contract, qty=qty, fee=qty * 2, exec_id=row["ExecID"], **attrs))
            if index == 0:
                attrs.update(ref="PAPER-HIST-1-R1", perm_id=900, order_id=900)
                self.ib.executions.append(self.fill(contract, qty=65, fee=130, exec_id="E1-R1", **attrs))

        class LastDay(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2025, 1, 28, 19, tzinfo=tz)

        with patch.object(trader, "datetime", LastDay):
            self.invoke("export")  # Keep the raw export unmapped for downstream tests.
        raw = self.run_dir / "ibkr"
        for file in self.run_dir.rglob("*"):
            if file.is_file():
                self.assertNotIn(ACCOUNT, file.read_text())
        self.assertEqual(len(recon.read_csv(raw / "contract_snapshot.csv", ["min_tick", "price_magnifier"])), 4)
        nav = mapping.normalize("nav", raw / "flex_nav_raw.csv")
        self.assertEqual(nav[0]["equity"], Decimal(self.ib.equity))
        self.assertEqual(mapping.normalize("positions", raw / "flex_positions_raw.csv"), [])
        lookup = mapping.read_manual_map(Path(manual[-1]))
        fills = mapping.normalize("ib_api", raw / "ib_api_executions.csv", closes=mapping.read_closes(
            FIXTURES / "marks.csv"), trade_zone=ZONE, manual=lookup)
        self.assertEqual(fills[0]["order_ref"], "PAPER-HIST-1")
        self.assertEqual(fills[0]["multiplier"], 200)
        # Let reconciliation apply the manual map to normalized order rows.
        orders = mapping.normalize("orders", raw / "broker_orders_raw.csv")
        for normalized, raw_order in zip(orders, recon.read_csv(raw / "broker_orders_raw.csv", ["PermID"])):
            normalized["perm_id"] = raw_order["PermID"]
        fill_path, order_path = self.run_dir / "fills.csv", self.run_dir / "orders.csv"
        mapping.write_csv(fill_path, mapping.FILLS, fills)
        mapping.write_csv(order_path, mapping.ORDERS + ["perm_id"], orders)
        files = dict(signals=FIXTURES / "signal_log.csv", tickets=FIXTURES / "order_ticket.csv", fills=fill_path,
                     orders=order_path, context=FIXTURES / "context.json", replay=FIXTURES / "replay",
                     marks=FIXTURES / "marks.csv", start_positions=FIXTURES / "starting_positions.csv",
                     position_dates=FIXTURES / "position_dates.csv", out=self.run_dir / "reconciled",
                     manual_map=Path(manual[-1]), trade_timezone="America/New_York")
        # The API snapshot covers the last day; prior dated snapshots are archived fixture evidence.
        for name, columns in (("positions", mapping.POSITIONS), ("nav", mapping.NAV)):
            path = self.run_dir / f"{name}.csv"
            old = mapping.normalize(name, FIXTURES / f"flex_{name}.csv", default_currency="USD")
            date_column = "as_of" if name == "positions" else "date"
            last = mapping.normalize(name, raw / f"flex_{name}_raw.csv")
            mapping.write_csv(path, columns, [row for row in old if row[date_column] < "2025-01-28"] + last)
            files[name] = path
        recon.main([str(item) for name, value in files.items() for item in ("--" + name.replace("_", "-"), value)])
        self.assertEqual(recon.read_csv(files["out"] / "step_deviations.csv", []), [])


if __name__ == "__main__":
    unittest.main()
