"""Diagnostics around the existing native timing correction; no signal changes."""
from pathlib import Path

import pandas as pd

from research.gc_gc2_report_replication.strategy import WFABacktestStrategy as ExistingStrategy
from src.engine.data.math_utils import dollar_neutral_qty


class ResearchStrategy(ExistingStrategy):
    def __init__(self, config):
        super().__init__(config)
        self.sizing_audit = []
        self._signal_nav = None

    def _execute_signal(self, z, price_a, price_b, nav, date_val):
        self._signal_nav = nav
        return super()._execute_signal(z, price_a, price_b, nav, date_val)

    def _do_enter_tranche(self, direction, qty_a, qty_b, date_val, z, price_a, price_b):
        nav, sigma, beta = self._signal_nav, self._is_sigma, self._is_beta
        distance = self.config.stop_loss_z - self.config.entry_z
        expected = dollar_neutral_qty(nav, self.config.risk_pct, distance, sigma,
                                     price_a, self.config.mult_a, price_b, self.config.mult_b, beta)
        assert (qty_a, qty_b) == tuple(float(round(q)) for q in expected)
        assert self.config.mult_a == self.config.mult_b == 50
        pending_before = len(self._pending_native_orders)
        super()._do_enter_tranche(direction, qty_a, qty_b, date_val, z, price_a, price_b)
        orders = self._pending_native_orders[pending_before:]
        assert len(orders) == 2
        notion_a, notion_b = qty_a * price_a * 50, qty_b * price_b * 50
        uncapped = nav * self.config.risk_pct / (distance * sigma)
        self.sizing_audit.append(dict(
            signal_date=str(date_val), signal_ns=int(self.clock.timestamp_ns()), direction=direction,
            z=z, nav_usd=nav, sigma=sigma, beta=beta, price_a=price_a, price_b=price_b,
            multiplier_a=self.config.mult_a, multiplier_b=self.config.mult_b,
            qty_a=qty_a, qty_b=qty_b, expected_qty_a_unrounded=expected[0],
            expected_qty_b_unrounded=expected[1], notional_a=notion_a, notional_b=notion_b,
            target_risk_usd=nav*self.config.risk_pct, uncapped_leg_a_notional=uncapped,
            cap_binding=uncapped > 100_000_000,
            formula_stop_risk_fraction=distance*sigma*notion_a/nav,
            actual_entry_z_risk_proxy_fraction=(self.config.stop_loss_z-abs(z))*sigma*notion_a/nav,
            hedge_notional_ratio=notion_b/notion_a,
            order_id_a=str(orders[0][0].client_order_id), order_id_b=str(orders[1][0].client_order_id)))

    def on_stop(self):
        # A last-close forced exit has no subsequent observation. Keep open
        # native positions marked, rather than violating the requested timing.
        for order, decision in self._pending_native_orders:
            self.timing_expired_orders.append(dict(client_order_id=str(order.client_order_id), **decision))
        self._pending_native_orders = []

    def export_timing_audit(self, output_dir):
        super().export_timing_audit(output_dir)
        out = Path(output_dir)
        pd.DataFrame(self.sizing_audit).to_csv(out/"sizing_audit.csv", index=False)
        # The reused generic timing implementation has legacy GC column names.
        # Rename exports only; leave its tested synchronization logic intact.
        rename = {"gc_source_ns":"a_source_ns", "gc2_source_ns":"b_source_ns",
                  "gc_available_ns":"a_available_ns", "gc2_available_ns":"b_available_ns",
                  "gc_close":"a_close", "gc2_close":"b_close"}
        for filename in ("timing_decisions.csv", "timing_signals.csv", "timing_fills.csv", "timing_unsubmitted_at_end.csv"):
            path = out/filename
            try:
                frame = pd.read_csv(path)
            except pd.errors.EmptyDataError:
                continue
            frame.rename(columns=rename).to_csv(path,index=False)

