"""Timing-only research subclass of the original NautilusTrader strategy.

All estimation, signals, stops, sizing and fee configuration are inherited.
Native orders decided at close D are submitted only after both books have
processed the next observed close. NautilusTrader alone matches those orders.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from nautilus_trader.model.data import Bar
from nautilus_trader.model.enums import TimeInForce
from nautilus_trader.model.objects import Quantity

from src.strategies.backtest.strategy import WFABacktestStrategy as OriginalStrategy
from src.strategies.base.config import WFAStrategyConfig
from src.engine.data.loader import SIZE_PREC

DAY_NS = 86_400_000_000_000
START_DATE = pd.Timestamp("2023-01-04").date()
END_DATE = pd.Timestamp("2026-04-10").date()


def completed_bars(bars):
    """Keep source-day labels/prices; publish each UTC daily bar at D+1."""
    return [Bar(bar_type=b.bar_type, open=b.open, high=b.high, low=b.low,
                close=b.close, volume=b.volume, ts_event=b.ts_event,
                ts_init=b.ts_event+DAY_NS) for b in bars]


class WFABacktestStrategy(OriginalStrategy):
    def __init__(self, config):
        super().__init__(config)
        self._paired_ns = None
        self._pending_native_orders = []
        self._order_decisions = {}
        self._terminal = False
        self.timing_decisions = []
        self.timing_signals = []
        self.timing_fills = []
        self.timing_expired_orders = []

    def _context(self):
        a = self.cache.bar(self._bar_type_a)
        b = self.cache.bar(self._bar_type_b)
        return dict(gc_source_ns=int(a.ts_event), gc2_source_ns=int(b.ts_event),
                    gc_available_ns=int(a.ts_init), gc2_available_ns=int(b.ts_init),
                    clock_ns=int(self.clock.timestamp_ns()),
                    gc_close=float(a.close), gc2_close=float(b.close))

    def on_bar(self, bar):
        if bar.bar_type not in (self._bar_type_a, self._bar_type_b):
            return
        a = self.cache.bar(self._bar_type_a)
        b = self.cache.bar(self._bar_type_b)
        if a is None or b is None or a.ts_event != b.ts_event or a.ts_init != b.ts_init:
            return
        if self._paired_ns == a.ts_event:
            return
        self._paired_ns = a.ts_event
        date = pd.Timestamp(a.ts_event, unit="ns", tz="UTC").date()
        if date < START_DATE or date > END_DATE:
            return
        context = self._context()
        assert context["gc_available_ns"] <= context["clock_ns"]
        assert context["gc2_available_ns"] <= context["clock_ns"]
        # Flush precommitted prior-date orders only after BOTH native books
        # contain the current completed close. No fills are fabricated here.
        pending, self._pending_native_orders = self._pending_native_orders, []
        for order, decision in pending:
            assert decision["gc_source_ns"] < a.ts_event
            assert decision["clock_ns"] < context["clock_ns"]
            self.submit_order(order)
        previous_count = len(self.rec_signals)
        self.timing_decisions.append(context)
        # Original WFA code, including its current-observation estimation,
        # position state and pre-fill NAV recording, remains unchanged.
        self._process_wfa_bar(float(a.close), float(b.close), date)
        for signal in self.rec_signals[previous_count:]:
            self.timing_signals.append({**context, **signal})

    def _submit_market(self, instrument_id, side, qty):
        # Same factory, quantity, side and GTC as the original method; only
        # submission is deferred until the next synchronized completed pair.
        order = self.order_factory.market(
            instrument_id=instrument_id, order_side=side,
            quantity=Quantity.from_str(f"{qty:.0f}" if self.config.integer_qty else f"{qty:.{SIZE_PREC}f}"),
            time_in_force=TimeInForce.GTC)
        decision = self._context()
        self._order_decisions[str(order.client_order_id)] = decision
        self._pending_native_orders.append((order, decision))

    def on_order_filled(self, event):
        context = self._context()
        assert context["gc_source_ns"] == context["gc2_source_ns"]
        assert context["gc_available_ns"] <= event.ts_event
        assert context["gc2_available_ns"] <= event.ts_event
        assert event.ts_event == context["clock_ns"]
        decision = self._order_decisions.get(str(event.client_order_id))
        if not self._terminal:
            assert decision is not None
            assert decision["gc_source_ns"] < context["gc_source_ns"]
            assert decision["clock_ns"] < event.ts_event
        expected_close = context["gc_close"] if event.instrument_id == self._iid_a else context["gc2_close"]
        # Native L1 book simulation can move fills by its unchanged 1e-6 tick.
        assert abs(float(event.last_px)-expected_close) <= 2.1e-6
        self.timing_fills.append({**context, "fill_ns":int(event.ts_event),
                                  "instrument_id":str(event.instrument_id),
                                  "client_order_id":str(event.client_order_id),
                                  "quantity":float(event.last_qty), "price":float(event.last_px),
                                  "commission":str(event.commission),
                                  "decision_ns":decision["clock_ns"] if decision else None,
                                  "decision_source_ns":decision["gc_source_ns"] if decision else None,
                                  "scheduled_terminal_liquidation":self._terminal})

    def on_stop(self):
        # Retain the original scheduled end-of-backtest flattening convention.
        # Last-date intents cannot be filled on a future date inside this
        # sample; cancel them, and close only actual native held positions.
        for order, decision in self._pending_native_orders:
            self.timing_expired_orders.append(dict(client_order_id=str(order.client_order_id), **decision))
        self._pending_native_orders = []
        self._terminal = True
        self.close_all_positions(self._iid_a)
        self.close_all_positions(self._iid_b)

    def export_timing_audit(self, output_dir):
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        for name, records in [("decisions", self.timing_decisions), ("signals", self.timing_signals),
                              ("fills", self.timing_fills), ("unsubmitted_at_end", self.timing_expired_orders)]:
            pd.DataFrame(records).to_csv(out/f"timing_{name}.csv", index=False)
        (out/"timing_counts.json").write_text(json.dumps(dict(
            decisions=len(self.timing_decisions), signals=len(self.timing_signals),
            fill_events=len(self.timing_fills), unsubmitted_at_end=len(self.timing_expired_orders),
            terminal_fill_events=sum(r["scheduled_terminal_liquidation"] for r in self.timing_fills)), indent=2)+"\n")


WFAStrategy = WFABacktestStrategy
