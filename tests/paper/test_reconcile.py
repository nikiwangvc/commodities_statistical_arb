"""Offline reconciliation cases based on the corrected V1 control CBCSC trade."""

from decimal import Decimal
from pathlib import Path
import shutil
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
        self.marks = FIXTURE / "marks.csv"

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
            normalized = mapping.normalize(name, path, zone=ZONE, default_currency="USD",
                                           closes=mapping.read_closes(self.marks))
            mapping.write_csv(self.work / f"{name}.csv", fields, normalized)
            self.assertNotIn("DU0000000", (self.work / f"{name}.csv").read_text())
        options = {
            "signals": FIXTURE / "signal_log.csv", "tickets": FIXTURE / "order_ticket.csv",
            "fills": self.work / "flex.csv", "orders": self.work / "orders.csv",
            "positions": self.work / "positions.csv", "nav": self.work / "nav.csv",
            "start-positions": FIXTURE / "starting_positions.csv", "context": FIXTURE / "context.json",
            "replay": FIXTURE / "replay", "marks": self.marks, "out": self.out,
            "position-dates": FIXTURE / "position_dates.csv", "trade-timezone": "America/New_York",
        }
        self.recon_args = [part for option, value in options.items() for part in ("--" + option, str(value))]
        recon.main(self.recon_args)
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

    def test_mobile_order_identity_and_api_normalization(self):
        mobile_id = "02c35fbf.0002ee0b.6b06d7e0.0001"
        mobile_map = self.work / "manual_order_map.csv"
        mobile_map.write_text(
            "ticket_id,ib_order_id,perm_id\nDIAG-CSC," + mobile_id + ",\nDIAG-CB,,697772767\n"
        )
        matches = mapping.read_manual_map(mobile_map)
        raw = self.work / "mobile.csv"
        raw.write_text(
            "OrderID,ExecID,DateTime,LocalSymbol,Multiplier,PriceMagnifier,Currency,Side,Quantity,TradePrice,Commission,source\n"
            + mobile_id + ",151134289S,2026-11-25 13:38:23,CSCF7,20000,1,USD,SELL,1,1.583,2.96,mobile_trade_details\n"
        )
        fill, = mapping.normalize("ib_api", raw, zone=ZONE, manual=matches)
        self.assertEqual(fill["order_ref"], "DIAG-CSC")
        self.assertEqual(fill["notional"], Decimal("31660"))
        self.assertEqual(mapping.manual_ref("", "", "697772767", matches), "DIAG-CB")
        mobile_map.write_text("ticket_id,perm_id\nDIAG-CSC," + mobile_id + "\n")
        with self.assertRaisesRegex(ValueError, "Invalid or conflicting"):
            mapping.read_manual_map(mobile_map)

    def test_diag_cli_accepts_missing_replay_valuations(self):
        self.execute()
        replay = self.work / "replay"
        shutil.copytree(FIXTURE / "replay", replay)
        daily = replay / "actual_daily_union.csv"
        baseline = rows(daily)
        baseline[-1].update(net_pnl="", equity="")
        mapping.write_csv(daily, baseline[0].keys(), baseline)
        self.recon_args[self.recon_args.index("--replay") + 1] = str(replay)
        recon.main([*self.recon_args, "--version", "diag_d1"])
        final = rows(self.out / "daily_pnl_diff.csv")[-1]
        self.assertEqual(final["date"], LAST)
        self.assertEqual(final["replay_pnl"], "")
        self.assertEqual(final["replay_equity"], "")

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
        closes = mapping.read_closes(FIXTURE / "marks.csv")
        flex = mapping.normalize("flex", FIXTURE / "flex_trades.csv", zone=ZONE, closes=closes)
        tws = mapping.normalize("tws", FIXTURE / "tws_trades.csv", zone=ZONE, closes=closes)
        self.assertEqual(flex, tws)
        self.assertEqual({row["local_symbol"][:-2]: float(row["multiplier"]) for row in flex},
                         {product: MULT[product] for product in ("CB", "CSC")})
        # Compare deterministic report files with the existing replication comparison utility.
        prior_output = self.out
        self.out = self.work / "rerun"
        self.execute()
        comparison = subprocess.run([sys.executable, str(ROOT / "scripts/compare_replication_outputs.py"),
                                     str(prior_output), str(self.out)], capture_output=True, text=True, check=True)
        self.assertIn("7 files: ALL_EQUIVALENT", comparison.stdout)

    def test_mixed_cb_prices_match_replay(self):
        self.fills[0]["Multiplier"] = "20000"
        self.fills[2].update(TradePrice="2.661", Multiplier="20000")
        self.execute()
        self.assertEqual(self.deviations, [])
        self.assertEqual(Decimal(self.pnl[LAST]["strategy_equity"]), Decimal("9739954"))
        audit = {row["exec_id"]: row for row in rows(self.out / "fill_price_audit.csv")}
        self.assertEqual(audit["E1"]["price_basis"], "strategy_quote_full_multiplier")
        self.assertEqual(audit["E3"]["price_basis"], "unmagnified_quote")
        self.assertEqual(Decimal(audit["E3"]["ibkr_notional"]), Decimal("53220"))

    def test_reconciliation_rejects_incorrect_notional(self):
        self.execute()
        path = self.work / "flex.csv"
        fills = rows(path)
        fills[0]["ibkr_notional"] = str(Decimal(fills[0]["ibkr_notional"]) + Decimal("0.02"))
        mapping.write_csv(path, mapping.FILLS, fills)
        result = subprocess.run([sys.executable, str(ROOT / "scripts/paper/reconcile_ibkr.py"), *self.recon_args],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Normalized price basis or notional disagrees", result.stderr)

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

    def test_mes_manual_test_round_trip_keeps_native_units(self):
        base = dict(self.fills[-2], Symbol="MESH5", Expiry="202503", Multiplier="5")
        self.fills.extend([
            dict(base, ExecID="MES-1", OrderID="901", OrderReference="TEST-MES-BUY", Quantity="1",
                 TradePrice="6050.25", IBCommission="-2", **{"Buy/Sell": "BUY"}),
            dict(base, ExecID="MES-2", OrderID="902", OrderReference="TEST-MES-SELL", Quantity="-1",
                 TradePrice="6049.25", IBCommission="-2", **{"Buy/Sell": "SELL"}),
        ])
        self.marks = self.work / "marks.csv"
        self.marks.write_text((FIXTURE / "marks.csv").read_text() + f"{LAST},MESH5,6051,5\n")
        self.change_nav(LAST, -9)
        self.execute()
        self.assertEqual(self.deviations, [])
        self.assertEqual(Decimal(self.pnl[LAST]["manual_pnl"]), -9)
        audit = {row["exec_id"]: row for row in rows(self.out / "fill_price_audit.csv")}
        self.assertEqual(audit["MES-1"]["price_basis"], "manual_native")
        self.assertEqual(Decimal(audit["MES-1"]["price"]), Decimal("6050.25"))


class PriceUnitTests(unittest.TestCase):
    def test_export_bases_and_notionals(self):
        fills = mapping.normalize("flex", FIXTURE / "price_units.csv",
                                  closes=mapping.read_closes(FIXTURE / "price_units_marks.csv"))
        expected = [
            ("135", 200, "strategy_quote_full_multiplier", "27000"),
            ("135", 200, "unmagnified_quote", "27000"),
            ("135", 200, "strategy_quote", "27000"),
            ("1.558", 20000, "strategy_quote", "31160"),
            ("325", 50, "unmagnified_quote", "16250"),
            ("6050.25", 5, "manual_native", "30251.25"),
        ]
        self.assertEqual(len(fills), len(expected))
        for fill, (price, point_value, basis, notional) in zip(fills, expected):
            self.assertEqual((fill["price"], fill["multiplier"], fill["price_basis"]),
                             (Decimal(price), point_value, basis))
            self.assertEqual(fill["notional"], Decimal(notional))
            self.assertEqual(fill["ibkr_notional"], fill["notional"])
        self.assertEqual(fills[-1]["is_manual_test"], "true")

    def test_refuse_ambiguous_and_inconsistent_inputs(self):
        with self.assertRaisesRegex(ValueError, "CB1 .*same-date reference close"):
            mapping.normalize("flex", FIXTURE / "price_units.csv")
        with self.assertRaisesRegex(ValueError, "Ambiguous or inconsistent"):
            mapping.normalize_price("CBF7", Decimal("13.5"), Decimal("20000"), Decimal("135"))
        with self.assertRaisesRegex(ValueError, "Ambiguous or inconsistent"):
            mapping.normalize_price("CBF7", Decimal("1.35"), Decimal("200"), Decimal("135"))
        with self.assertRaisesRegex(ValueError, "Ambiguous or inconsistent"):
            mapping.normalize_price("CBF7", Decimal("135"), Decimal("400"), Decimal("135"), "2")
        with self.assertRaisesRegex(ValueError, "notional"):
            mapping.normalize_price("CSCF7", Decimal("1.558"), Decimal("200"), None)

    def test_contract_map_override_and_export_inspector(self):
        with TemporaryDirectory() as temp:
            contract_map = Path(temp) / "contract_map.csv"
            contract_map.write_text("local_symbol,price_magnifier\nCBF7,10\n")
            source = Path(temp) / "export.csv"
            sample = rows(FIXTURE / "price_units.csv")[0]
            sample.update(TradePrice="13.5", Multiplier="2000")
            mapping.write_csv(source, sample.keys(), [sample])
            output = Path(temp) / "normalized.csv"
            subprocess.run([sys.executable, str(ROOT / "scripts/paper/ibkr_mapping.py"), "flex",
                            str(source), str(output), "--contract-map", str(contract_map),
                            "--marks", str(FIXTURE / "price_units_marks.csv")], check=True)
            self.assertEqual(Decimal(rows(output)[0]["price"]), Decimal("135"))
            source.write_text("Account,Header,AccountId\nAccount,Data,U1234567\n"
                              "Trades,Header,Symbol,TradePrice\nTrades,Data,MES,6050.25\n")
            sectioned = subprocess.run([sys.executable, str(ROOT / "scripts/paper/inspect_ibkr_export.py"), str(source)],
                                       check=True, text=True, capture_output=True)
            self.assertIn("Data rows: 2", sectioned.stdout)
            self.assertIn("index points (1 rows)", sectioned.stdout)
            self.assertNotIn("U1234567", sectioned.stdout)
        result = subprocess.run([sys.executable, str(ROOT / "scripts/paper/inspect_ibkr_export.py"),
                                 str(FIXTURE / "price_units.csv"), "--marks", str(FIXTURE / "price_units_marks.csv")],
                                check=True, text=True, capture_output=True)
        self.assertIn("Data rows: 6", result.stdout)
        self.assertIn("index points (1 rows)", result.stdout)
        self.assertIn("cents/lb (2 rows)", result.stdout)
        self.assertIn("USD/lb (2 rows)", result.stdout)
        self.assertNotIn("DU0000000", result.stdout)


if __name__ == "__main__":
    unittest.main()
