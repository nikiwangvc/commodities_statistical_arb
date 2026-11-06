"""Timing-corrected research subclass of the repo's original NautilusTrader strategy.

Everything that decides trades (estimation, z-score signals, stops, holding limit,
sizing, fees) is inherited unchanged from src/strategies. Only WHEN data is seen
and orders are submitted changes, to remove the original engine's look-ahead:

  * A daily bar stamped UTC day D is published at D+1 00:00 UTC.
  * The strategy acts only when BOTH legs' bars for the same day are in the cache
    (the original on_bar read leg B's previous-day bar on ~half of all days).
  * Orders decided on day D are submitted after both books hold day D+1's close,
    so they fill at the next paired close. NautilusTrader does all matching/accounting.

Also records audits: every paired decision, signal, fill, model re-estimate and
entry sizing (with the expected native quantities re-derived and asserted).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from nautilus_trader.model.data import Bar
from nautilus_trader.model.enums import TimeInForce
from nautilus_trader.model.objects import Quantity

from src.strategies.backtest.strategy import WFABacktestStrategy as OriginalStrategy
from src.strategies.base.config import WFAStrategyConfig  # noqa: F401  (re-exported for single_lag)
from src.engine.data.loader import SIZE_PREC
from src.engine.data.math_utils import dollar_neutral_qty

DAY_NS = 86_400_000_000_000
START_DATE = pd.Timestamp("2023-01-04").date()
END_DATE = pd.Timestamp("2026-04-10").date()


def completed_bars(bars):
    """Keep source-day labels/prices; publish each UTC daily bar at D+1."""
    return [Bar(bar_type=b.bar_type, open=b.open, high=b.high, low=b.low, close=b.close,
                volume=b.volume, ts_event=b.ts_event, ts_init=b.ts_event + DAY_NS) for b in bars]


class WFABacktestStrategy(OriginalStrategy):
    def __init__(self, config):
        super().__init__(config)
        self._paired_ns = None
        self._pending_native_orders = []
        self._order_decisions = {}
        self._terminal = False
        self._signal_nav = None
        self.timing_decisions, self.timing_signals, self.timing_fills = [], [], []
        self.timing_expired_orders, self.estimation_audit, self.sizing_audit = [], [], []

    # ---------------- synchronized timing ----------------
    def _context(self):
        a, b = self.cache.bar(self._bar_type_a), self.cache.bar(self._bar_type_b)
        return dict(a_source_ns=int(a.ts_event), b_source_ns=int(b.ts_event),
                    a_available_ns=int(a.ts_init), b_available_ns=int(b.ts_init),
                    clock_ns=int(self.clock.timestamp_ns()), a_close=float(a.close), b_close=float(b.close))

    def on_bar(self, bar):
        if bar.bar_type not in (self._bar_type_a, self._bar_type_b):
            return
        a, b = self.cache.bar(self._bar_type_a), self.cache.bar(self._bar_type_b)
        if a is None or b is None or a.ts_event != b.ts_event or a.ts_init != b.ts_init:
            return                                    # wait until both legs show the same day
        if self._paired_ns == a.ts_event:
            return
        self._paired_ns = a.ts_event
        date = pd.Timestamp(a.ts_event, unit="ns", tz="UTC").date()
        if date < START_DATE or date > END_DATE:
            return
        context = self._context()
        assert context["a_available_ns"] <= context["clock_ns"] and context["b_available_ns"] <= context["clock_ns"]
        pending, self._pending_native_orders = self._pending_native_orders, []
        for order, decision in pending:               # submit prior-day decisions now
            assert decision["a_source_ns"] < a.ts_event and decision["clock_ns"] < context["clock_ns"]
            self.submit_order(order)
        previous = len(self.rec_signals)
        self.timing_decisions.append(context)
        self._process_wfa_bar(float(a.close), float(b.close), date)   # original WFA logic, unchanged
        for signal in self.rec_signals[previous:]:
            self.timing_signals.append({**context, **signal})

    def _submit_market(self, instrument_id, side, qty):
        order = self.order_factory.market(
            instrument_id=instrument_id, order_side=side,
            quantity=Quantity.from_str(f"{qty:.0f}" if self.config.integer_qty else f"{qty:.{SIZE_PREC}f}"),
            time_in_force=TimeInForce.GTC)
        decision = self._context()
        self._order_decisions[str(order.client_order_id)] = decision
        self._pending_native_orders.append((order, decision))

    def on_order_filled(self, event):
        context = self._context()
        assert context["a_source_ns"] == context["b_source_ns"]
        assert context["a_available_ns"] <= event.ts_event and context["b_available_ns"] <= event.ts_event
        assert event.ts_event == context["clock_ns"]
        decision = self._order_decisions.get(str(event.client_order_id))
        if not self._terminal:
            assert decision is not None and decision["a_source_ns"] < context["a_source_ns"]
            assert decision["clock_ns"] < event.ts_event
        expected = context["a_close"] if event.instrument_id == self._iid_a else context["b_close"]
        assert abs(float(event.last_px) - expected) <= 2.1e-6     # native book tick is 1e-6
        self.timing_fills.append({**context, "fill_ns": int(event.ts_event), "instrument_id": str(event.instrument_id),
                                  "client_order_id": str(event.client_order_id), "quantity": float(event.last_qty),
                                  "price": float(event.last_px), "commission": str(event.commission),
                                  "decision_ns": decision["clock_ns"] if decision else None,
                                  "decision_source_ns": decision["a_source_ns"] if decision else None,
                                  "scheduled_terminal_liquidation": self._terminal})

    def on_stop(self):
        # No forced last-close exit (there is no later observation to fill at);
        # expire undelivered intents and keep any open native position marked.
        for order, decision in self._pending_native_orders:
            self.timing_expired_orders.append(dict(client_order_id=str(order.client_order_id), **decision))
        self._pending_native_orders = []

    # ---------------- audits (no effect on trading) ----------------
    def _on_estimate_updated(self):
        super()._on_estimate_updated()
        window = self.timing_decisions[-self.config.in_sample:]
        self.estimation_audit.append(dict(
            date=pd.Timestamp(window[-1]["a_source_ns"], unit="ns", tz="UTC").date(),
            training_start=pd.Timestamp(window[0]["a_source_ns"], unit="ns", tz="UTC").date(),
            training_end=pd.Timestamp(window[-1]["a_source_ns"], unit="ns", tz="UTC").date(),
            observations=len(window), bar_number=self._current_n,
            johansen_ok=self._johansen_ok, beta=self._is_beta, mu=self._is_mu, sigma=self._is_sigma))

    def _execute_signal(self, z, price_a, price_b, nav, date_val):
        self._signal_nav = nav
        return super()._execute_signal(z, price_a, price_b, nav, date_val)

    def _do_enter_tranche(self, direction, qty_a, qty_b, date_val, z, price_a, price_b):
        nav, sigma, beta = self._signal_nav, self._is_sigma, self._is_beta
        ma, mb = self.config.mult_a, self.config.mult_b
        distance = self.config.stop_loss_z - self.config.entry_z
        expected = dollar_neutral_qty(nav, self.config.risk_pct, distance, sigma, price_a, ma, price_b, mb, beta)
        assert (qty_a, qty_b) == tuple(float(round(q)) for q in expected)
        before = len(self._pending_native_orders)
        super()._do_enter_tranche(direction, qty_a, qty_b, date_val, z, price_a, price_b)
        orders = self._pending_native_orders[before:]
        assert len(orders) == 2
        notion_a, notion_b = qty_a * price_a * ma, qty_b * price_b * mb
        uncapped = nav * self.config.risk_pct / (distance * sigma)
        self.sizing_audit.append(dict(
            signal_date=str(date_val), direction=direction, z=z, nav_usd=nav, sigma=sigma, beta=beta,
            price_a=price_a, price_b=price_b, multiplier_a=ma, multiplier_b=mb, qty_a=qty_a, qty_b=qty_b,
            expected_qty_a_unrounded=expected[0], expected_qty_b_unrounded=expected[1],
            notional_a=notion_a, notional_b=notion_b, target_risk_usd=nav * self.config.risk_pct,
            uncapped_leg_a_notional=uncapped, cap_binding=uncapped > 100_000_000,
            formula_stop_risk_fraction=distance * sigma * notion_a / nav,
            hedge_notional_ratio=notion_b / notion_a, gross_notional_to_nav=(notion_a + notion_b) / nav,
            order_id_a=str(orders[0][0].client_order_id), order_id_b=str(orders[1][0].client_order_id)))

    def export_timing_audit(self, output_dir):
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        for name, records in [("decisions", self.timing_decisions), ("signals", self.timing_signals),
                              ("fills", self.timing_fills), ("unsubmitted_at_end", self.timing_expired_orders)]:
            pd.DataFrame(records).to_csv(out / f"timing_{name}.csv", index=False)
        pd.DataFrame(self.estimation_audit).to_csv(out / "estimation_audit.csv", index=False)
        pd.DataFrame(self.sizing_audit).to_csv(out / "sizing_audit.csv", index=False)
        (out / "model_window_records.json").write_text(json.dumps(self.rec_windows, default=str, indent=2) + "\n")
        (out / "timing_counts.json").write_text(json.dumps(dict(
            decisions=len(self.timing_decisions), signals=len(self.timing_signals),
            fill_events=len(self.timing_fills), unsubmitted_at_end=len(self.timing_expired_orders),
            terminal_fill_events=sum(r["scheduled_terminal_liquidation"] for r in self.timing_fills)), indent=2) + "\n")


WFAStrategy = WFABacktestStrategy
