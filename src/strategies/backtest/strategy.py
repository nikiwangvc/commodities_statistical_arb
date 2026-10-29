"""WFABacktestStrategy — NautilusTrader backtest implementation.

Inherits WFAStrategyBase and implements the three execution hooks using
NautilusTrader's backtest engine (submit_order / portfolio API).
"""
from __future__ import annotations

import logging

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
    """Backtest-specific strategy: submits market orders via NautilusTrader engine."""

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
        self._submit_market(self._iid_a, side_a, qty_a)
        self._submit_market(self._iid_b, side_b, qty_b)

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
    ) -> None:
        order = self.order_factory.market(
            instrument_id = instrument_id,
            order_side    = side,
            quantity      = Quantity.from_str(
                f"{qty:.0f}" if self.config.integer_qty else f"{qty:.{SIZE_PREC}f}"
            ),
            time_in_force = TimeInForce.GTC,
        )
        self.submit_order(order)
