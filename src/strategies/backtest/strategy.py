"""WFABacktestStrategy — NautilusTrader backtest implementation.

Inherits WFAStrategyBase and implements the three execution hooks using
NautilusTrader's backtest engine (submit_order / portfolio API).
"""
from __future__ import annotations

import logging

import pandas as pd

from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import OrderSide, TimeInForce
from nautilus_trader.model.identifiers import InstrumentId, Venue
from nautilus_trader.model.objects import Quantity

from src.strategies.base.strategy import WFAStrategyBase, WFAStrategyConfig
from src.engine.data.loader import VENUE_NAME, SIZE_PREC

log = logging.getLogger(__name__)

# Re-export config so callers only need to import from this module.
__all__ = ["WFABacktestStrategy", "WFAStrategyConfig"]


class WFABacktestStrategy(WFAStrategyBase):
    """Backtest-specific strategy: submits market orders via NautilusTrader engine.

    Audit fix 1 (config.sync_legs). As delivered, on_bar fires on leg A's bar and reads leg B
    from the cache before leg B's bar of that date has arrived: leg B is priced and filled one
    bar late. With sync_legs the strategy acts once per date, when both cached bars carry the
    same date. With fill_lag_bars = 1 the orders decided at that close are submitted on the
    next completed pair, so both legs fill at the next paired close.
    """

    def __init__(self, config: WFAStrategyConfig) -> None:
        super().__init__(config)
        self._paired_ns: int | None = None
        self._pending_orders: list[tuple] = []      # (order, is_entry)
        self._terminal: bool = False
        self._market = None                         # PairMarket, attached by the runner
        self._submitting_entry: bool = False
        self._entry_fill_date = None
        self._clock_date = None
        self.rec_caps: list[dict] = []
        self.rec_rolls: list[dict] = []

    def attach_market(self, market) -> None:
        """Give the strategy per-date volume, tick and contract data (fixes 4 and 5)."""
        self._market = market

    # ── bar handling ───────────────────────────────────────────────────────

    def on_bar(self, bar) -> None:
        if not self.config.sync_legs:
            if bar.bar_type == self._bar_type_a:
                self._clock_date = pd.Timestamp(bar.ts_event, unit="ns", tz="UTC").date()
                if self._market is not None:
                    self._market.current_date = self._clock_date
            super().on_bar(bar)
            return

        if bar.bar_type not in (self._bar_type_a, self._bar_type_b):
            return
        bar_a = self.cache.bar(self._bar_type_a)
        bar_b = self.cache.bar(self._bar_type_b)
        if bar_a is None or bar_b is None or bar_a.ts_event != bar_b.ts_event:
            return                                   # the pair of this date is not complete yet
        if self._paired_ns == bar_a.ts_event:
            return
        self._paired_ns = bar_a.ts_event

        price_a, price_b = float(bar_a.close), float(bar_b.close)
        if price_a <= 0.0 or price_b <= 0.0:
            return
        date_val = pd.Timestamp(bar_a.ts_event, unit="ns", tz="UTC").date()
        self._clock_date = date_val
        if self._market is not None:
            self._market.current_date = date_val

        # Orders decided on the previous pair: both books now hold this date's close.
        pending, self._pending_orders = self._pending_orders, []
        for order, is_entry in pending:
            self.submit_order(order)
            if is_entry:
                self._entry_fill_date = date_val

        self._roll_if_needed(date_val)
        self._process_wfa_bar(price_a, price_b, date_val)

    def on_stop(self) -> None:
        if not self.config.sync_legs:
            super().on_stop()
            return
        unfilled_entry = any(is_entry for _, is_entry in self._pending_orders)
        self._pending_orders = []
        self._terminal = True
        if unfilled_entry:
            # The entry was decided on the last date and never reached the market.
            self._tranches.clear()
            self._net_qty_a = self._net_qty_b = 0.0
            self._spread_dir = 0
            if self.rec_signals and self.rec_signals[-1]["action"] in ("long_spread", "short_spread"):
                self.rec_signals.pop()
        super().on_stop()
        self.close_all_positions(self._iid_a)
        self.close_all_positions(self._iid_b)

    # ── liquidity and rolls (audit fix 5) ──────────────────────────────────

    def _apply_liquidity_cap(self, qty_a: float, qty_b: float, date_val) -> tuple[float, float]:
        cap = float(self.config.max_participation or 0.0)
        if cap <= 0.0 or self._market is None:
            return qty_a, qty_b
        scale, detail = 1.0, {}
        for label, iid, qty in (("a", self._iid_a, qty_a), ("b", self._iid_b, qty_b)):
            leg = self._market.legs.get(str(iid))
            adv = leg.adv(date_val, self.config.adv_window) if leg is not None else None
            if not adv or adv <= 0.0:
                self.rec_caps.append({"date": date_val, "scale": 0.0, "reason": f"no volume for leg {label}"})
                return 0.0, 0.0
            actual = leg.actual_contracts(qty, date_val)
            detail[f"wanted_{label}"], detail[f"adv_{label}"] = actual, adv
            if actual > cap * adv:
                scale = min(scale, cap * adv / actual)
        if scale < 1.0:
            self.rec_caps.append({"date": date_val, "scale": scale, "reason": "participation cap", **detail})
        return qty_a * scale, qty_b * scale

    def _roll_if_needed(self, date_val) -> None:
        """Pay a round trip on a leg whose held contract changed while a position is open."""
        if not self.config.charge_rolls or self._market is None or not self._tranches:
            return
        if self._entry_fill_date is None or self._entry_fill_date >= date_val:
            return
        for iid, net in ((self._iid_a, self._net_qty_a), (self._iid_b, self._net_qty_b)):
            leg = self._market.legs.get(str(iid))
            if leg is None or abs(net) < 1e-10 or not leg.rolled(date_val):
                continue
            close_side = OrderSide.SELL if net > 0.0 else OrderSide.BUY
            open_side = OrderSide.BUY if net > 0.0 else OrderSide.SELL
            self._submit_market(iid, close_side, abs(net), immediate=True)
            self._submit_market(iid, open_side, abs(net), immediate=True)
            self.rec_rolls.append({"date": date_val, "instrument": str(iid), "engine_qty": abs(net)})

    # ── execution hooks ────────────────────────────────────────────────────

    def _do_enter_tranche(
        self,
        direction: int,
        qty_a:     float,
        qty_b:     float,
        date_val,
        z:         float,
        price_a:   float,
        price_b:   float,
    ) -> None:
        side_a = OrderSide.BUY  if direction > 0 else OrderSide.SELL
        side_b = OrderSide.SELL if direction > 0 else OrderSide.BUY
        self._submitting_entry = True
        try:
            self._submit_market(self._iid_a, side_a, qty_a)
            self._submit_market(self._iid_b, side_b, qty_b)
        finally:
            self._submitting_entry = False
        if not (self.config.sync_legs and self.config.fill_lag_bars >= 1):
            self._entry_fill_date = date_val

    def _do_exit_all(
        self,
        price_a: float,
        price_b: float,
        date_val,
        z:       float,
        reason:  str,
    ) -> None:
        if abs(self._net_qty_a) > 1e-10:
            side = OrderSide.SELL if self._net_qty_a > 0.0 else OrderSide.BUY
            self._submit_market(self._iid_a, side, abs(self._net_qty_a))
        if abs(self._net_qty_b) > 1e-10:
            side = OrderSide.SELL if self._net_qty_b > 0.0 else OrderSide.BUY
            self._submit_market(self._iid_b, side, abs(self._net_qty_b))

    def _get_nav(self) -> float:
        try:
            account = self.portfolio.account(Venue(VENUE_NAME))
            if account is None:
                return self.config.initial_cash
            balance = account.balance_total(USD)
            if balance is None:
                return self.config.initial_cash
            cash = float(balance.as_decimal())
            upnl_dict = self.portfolio.unrealized_pnls(Venue(VENUE_NAME), target_currency=USD)
            upnl = float(upnl_dict[USD].as_decimal()) if upnl_dict and USD in upnl_dict else 0.0
            return cash + upnl
        except Exception:
            log.exception("_get_nav failed; falling back to initial_cash")
            return self.config.initial_cash

    # ── helper ─────────────────────────────────────────────────────────────

    def _submit_market(
        self,
        instrument_id: InstrumentId,
        side:          OrderSide,
        qty:           float,
        immediate:     bool = False,
    ) -> None:
        order = self.order_factory.market(
            instrument_id = instrument_id,
            order_side    = side,
            quantity      = Quantity.from_str(
                f"{qty:.0f}" if self.config.integer_qty else f"{qty:.{SIZE_PREC}f}"
            ),
            time_in_force = TimeInForce.GTC,
        )
        defer = (self.config.sync_legs and self.config.fill_lag_bars >= 1
                 and not self._terminal and not immediate)
        if defer:
            self._pending_orders.append((order, self._submitting_entry))
        else:
            self.submit_order(order)
