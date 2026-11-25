"""Offline reconciliation cases based on the corrected V1 control CBCSC trade."""

from decimal import Decimal
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zoneinfo import ZoneInfo

from scripts.paper import ibkr_mapping as mapping
from scripts.paper import reconcile_ibkr as recon
from scripts.real_contract_ledger import MULT

FIXTURE = Path(__file__).with_name("fixtures")
ROOT = FIXTURE.parents[2]
ZONE = ZoneInfo("America/New_York")
FIRST, LAST = "2024-12-19", "2025-01-28"


def rows(path):
    return recon.read_csv(path, [])


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.fills = rows(FIXTURE / "flex_trades.csv")
        self.orders = rows(FIXTURE / "broker_orders.csv")
        self.positions = rows(FIXTURE / "flex_positions.csv")
        self.nav = rows(FIXTURE / "flex_nav.csv")
        self.position_columns = list(self.positions[0])
        self.out = self.work / "report"

    def execute(self):
        export_sets = (
            ("flex", self.fills, mapping.FILLS),
            ("orders", self.orders, mapping.ORDERS),
            ("positions", self.positions, mapping.POSITIONS),
            ("nav", self.nav, mapping.NAV),
        )
        for name, raw, fields in export_sets:
            path = self.work / f"{name}_raw.csv"
            mapping.write_csv(path, self.position_columns if name == "positions" else raw[0].keys(), raw)
            normalized = mapping.normalize(name, path, zone=ZONE, default_currency="USD")
            mapping.write_csv(self.work / f"{name}.csv", fields, normalized)
            self.assertNotIn("DU0000000", (self.work / f"{name}.csv").read_text())
        options = {
            "signals": FIXTURE / "signal_log.csv", "tickets": FIXTURE / "order_ticket.csv",
            "fills": self.work / "flex.csv", "orders": self.work / "orders.csv",
            "positions": self.work / "positions.csv", "nav": self.work / "nav.csv",
            "start-positions": FIXTURE / "starting_positions.csv", "context": FIXTURE / "context.json",
            "replay": FIXTURE / "replay", "marks": FIXTURE / "marks.csv", "out": self.out,
            "position-dates": FIXTURE / "position_dates.csv", "trade-timezone": "America/New_York",
        }
        recon.main([part for option, value in options.items() for part in ("--" + option, str(value))])
        self.deviations = rows(self.out / "step_deviations.csv")
        self.pnl = {row["date"]: row for row in rows(self.out / "daily_pnl_diff.csv")}
        self.diff = {(row["date"], row["local_symbol"]): row for row in rows(self.out / "daily_position_diff.csv")}
        self.exposure = rows(self.out / "execution_exposure.csv")
        self.order_summary = {row["order_ref"]: row for row in rows(self.out / "order_reconciliation.csv")}
        self.assertTrue((self.out / "reconciliation_report.md").is_file())
        for row in self.pnl.values():
            self.assertLessEqual(abs(Decimal(row["broker_equity_residual"])), recon.CENT)
            self.assertLessEqual(abs(Decimal(row["broker_pnl_residual"])), recon.CENT)
        for row in self.diff.values():
            self.assertEqual(Decimal(row["broker_residual"]), 0)

    def codes(self):
        return {row["code"] for row in self.deviations}

    def change_nav(self, day, amount):
        for row in self.nav:
            if row["ToDate"] >= day:
                row["EndingValue"] = str(Decimal(row["EndingValue"]) + amount)

    def leave_position(self, fill, signed_qty):
        self.positions.append(dict(AccountId="DU0000000", ReportDate=LAST, Symbol=fill["Symbol"],
                                   Quantity=abs(signed_qty), Side="Long" if signed_qty > 0 else "Short",
                                   CostBasisPrice=fill["TradePrice"], LevelOfDetail="SUMMARY"))

    def test_exact_match_and_tws(self):
        # Split a full fill at the same price to exercise aggregation and rerun deduplication.
        order = self.fills[0]
        extra = dict(order, ExecID="E1-B", Quantity="26", IBCommission="-52")
        order.update(Quantity="40", IBCommission="-80")
        self.fills.extend([extra, extra.copy()])
        self.execute()
        self.assertEqual(self.deviations, [])
        self.assertEqual(Decimal(self.pnl[LAST]["strategy_equity"]), Decimal("9739954"))
        self.assertEqual(int(self.order_summary["PAPER-HIST-1"]["executions"]), 2)
        for row in self.pnl.values():
            self.assertLessEqual(abs(Decimal(row["pnl_diff"])), recon.CENT)
            self.assertLessEqual(abs(Decimal(row["equity_diff"])), recon.CENT)
        for row in self.diff.values():
            self.assertEqual(Decimal(row["strategy_minus_replay"]), 0)
        flex = mapping.normalize("flex", FIXTURE / "flex_trades.csv", zone=ZONE)
        tws = mapping.normalize("tws", FIXTURE / "tws_trades.csv", zone=ZONE)
        self.assertEqual(flex, tws)
        self.assertEqual({row["local_symbol"][:-2]: float(row["multiplier"]) for row in flex},
                         {product: MULT[product] for product in ("CB", "CSC")})
        # Compare deterministic report files with the existing replication comparison utility.
        prior_output = self.out
        self.out = self.work / "rerun"
        self.execute()
        comparison = subprocess.run([sys.executable, str(ROOT / "scripts/compare_replication_outputs.py"),
                                     str(prior_output), str(self.out)], capture_output=True, text=True, check=True)
        self.assertIn("6 files: ALL_EQUIVALENT", comparison.stdout)

    def test_partial_fill(self):
        order = self.fills[-2]
        order.update(Quantity="-30", IBCommission="-60")
        self.orders[-2]["Status"] = "Cancelled"
        self.leave_position(order, 36)
        self.change_nav(LAST, 72)
        self.execute()
        self.assertIn("partial_fill", self.codes())
        self.assertIn("uneven_fill", self.codes())
        self.assertEqual(self.diff[LAST, "CBH5"]["strategy_qty"], "36")
        self.assertEqual(self.order_summary["PAPER-HIST-7"]["filled_qty"], "30")
        self.assertEqual(self.exposure[0]["residual_qty"], "36")

    def test_rejected_orders_leave_position_unchanged(self):
        for fill, signed_pos in zip(self.fills[-2:], (66, -81)):
            self.leave_position(fill, signed_pos)
        del self.fills[-2:]
        for order in self.orders[-2:]:
            order.update(Status="Rejected", WhyHeld="DU0000000", ErrorText="Rejected for DU0000000")
        self.change_nav(LAST, 294)
        self.execute()
        self.assertIn("rejection_or_cancellation", self.codes())
        self.assertIn("zero_fill", self.codes())
        self.assertNotIn("one_leg", self.codes())
        self.assertEqual(self.diff[LAST, "CBH5"]["strategy_qty"], "66")
        self.assertEqual(self.diff[LAST, "CSCH5"]["strategy_qty"], "-81")
        orders = rows(self.work / "orders.csv")
        self.assertEqual(orders[-1]["error_text"], "Rejected for [redacted]")

    def test_one_leg_fill_leaves_naked_exposure(self):
        order = self.fills.pop()
        self.leave_position(order, -81)
        self.orders.pop()
        self.change_nav(LAST, 162)
        self.execute()
        self.assertIn("one_leg", self.codes())
        self.assertEqual(self.diff[LAST, "CBH5"]["strategy_qty"], "0")
        self.assertEqual(self.diff[LAST, "CSCH5"]["strategy_qty"], "-81")
        self.assertEqual({(row["local_symbol"], row["residual_qty"]) for row in self.exposure},
                         {("CBH5", "0"), ("CSCH5", "-81")})

    def test_execution_price_slippage(self):
        self.fills[0]["TradePrice"] = "263.525"
        self.change_nav(FIRST, -330)
        self.execute()
        self.assertIn("execution_slippage", self.codes())
        self.assertEqual(Decimal(self.order_summary["PAPER-HIST-1"]["adverse_slippage_cost"]), 330)
        self.assertEqual(Decimal(self.pnl[FIRST]["pnl_diff"]), -330)
        self.assertEqual(Decimal(self.pnl[LAST]["equity_diff"]), -330)

    def test_manual_test_round_trip_excluded_from_strategy(self):
        # The two manual executions share an active strategy contract.
        base = self.fills[-2]
        self.fills.extend([
            dict(base, ExecID="MANUAL-1", OrderID="901", OrderReference="TEST-BUY", Quantity="1",
                 TradePrice="258.5", IBCommission="-2", **{"Buy/Sell": "BUY"}),
            dict(base, ExecID="MANUAL-2", OrderID="902", OrderReference="TEST-SELL", Quantity="-1",
                 TradePrice="258.475", IBCommission="-2", **{"Buy/Sell": "SELL"}),
        ])
        self.change_nav(LAST, -9)
        self.execute()
        self.assertEqual(self.deviations, [])
        self.assertEqual(self.order_summary["TEST-BUY"]["scope"], "manual")
        self.assertEqual(Decimal(self.pnl[LAST]["manual_pnl"]), -9)
        self.assertLessEqual(abs(Decimal(self.pnl[LAST]["equity_diff"])), recon.CENT)


if __name__ == "__main__":
    unittest.main()
