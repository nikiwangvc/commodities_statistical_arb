"""OrderExecutor — typed factory for TWAP place_fn closures.

Centralises all order-placement logic so that:
  * ``TwapExecutor.schedule()`` always receives a consistent, typed callable.
  * ``_resume_twap_for_signal()`` reconstructs closures from a single factory
    instead of duplicating inline closure definitions.
  * Roll orders and stoploss exits go through the same path as signal orders.

Usage
-----
    from src.engine.execution.order import OrderExecutor

    oe = OrderExecutor(adapter)

    # Signal entry (fixed-notional slicing)
    place_fn = oe.build_entry_place_fn(
        sym_a, exchange_a, side_a,
        sym_b, exchange_b, side_b,
        beta_ab=qty_b / qty_a,
        fallback_price_a=open_price_a,
    )
    executor.schedule(..., place_fn=place_fn, mode="entry", task_type="signal_open")

    # Signal/stoploss exit (fixed-qty slicing)
    place_fn = oe.build_exit_place_fn(
        sym_a, exchange_a, side_a,
        sym_b, exchange_b, side_b,
        beta_ab=qty_b / qty_a,
    )
    executor.schedule(..., place_fn=place_fn, mode="exit", task_type="signal_close")

    # Roll (single-symbol calendar-spread)
    place_fn = oe.build_roll_place_fn(old_contract, new_contract, close_side)
    executor.schedule(..., place_fn=place_fn, mode="exit", task_type="rollover")
"""
from __future__ import annotations

import logging
from typing import Callable, Optional

log = logging.getLogger(__name__)

# Valid task_type values (stored in twap_state.task_type).
TASK_SIGNAL_OPEN  = "signal_open"
TASK_SIGNAL_CLOSE = "signal_close"
TASK_STOPLOSS     = "stoploss_close"
TASK_ROLLOVER     = "rollover"


class OrderExecutor:
    """Factory for place_fn callables used by TwapExecutor.

    All methods return a callable with the signature
    ``(asset: str, side: str, qty_or_notional: float) -> order_id_str``
    that matches the ``place_fn`` contract expected by TwapExecutor.
    """

    def __init__(self, adapter) -> None:
        """
        Parameters
        ----------
        adapter : IBAdapter instance (or any object exposing the same interface).
        """
        self._adapter = adapter

    # ── entry (fixed-notional) ────────────────────────────────────────────

    def build_entry_place_fn(
        self,
        sym_a:            str,
        exchange_a:       str,
        side_a:           str,   # "BUY" or "SELL"
        sym_b:            str,
        exchange_b:       str,
        side_b:           str,
        beta_ab:          float, # qty_b / qty_a at signal time
        fallback_price_a: float, # T1 open price — used when live price unavailable
    ) -> Callable[[str, str, float], str]:
        """Return a place_fn for a combo entry order.

        The ``qty_or_notional`` argument received from TwapExecutor is a USD
        notional slice.  The closure converts it to contracts at the live
        market price (or fallback) on each tick.
        """
        adapter = self._adapter
        _sym_a = sym_a; _exch_a = exchange_a; _side_a = side_a
        _sym_b = sym_b; _exch_b = exchange_b; _side_b = side_b
        _beta  = beta_ab; _fb = fallback_price_a

        def _place(asset: str, side: str, notional_slice: float) -> str:
            live = adapter.get_last_price(_sym_a, _exch_a)
            pa   = live if (live and live > 0.0) else _fb
            q_a  = max(1, round(notional_slice / pa))
            q_b  = max(1, round(q_a * _beta))
            log.debug(
                "entry_place_fn: %s %s q_a=%d  %s %s q_b=%d  (notional=%.0f pa=%.4f)",
                _sym_a, _side_a, q_a, _sym_b, _side_b, q_b, notional_slice, pa,
            )
            return adapter.place_spread_combo_order(
                _sym_a, _exch_a, _side_a, q_a,
                _sym_b, _exch_b, _side_b, q_b,
            )

        return _place

    # ── exit / stoploss (fixed-qty) ───────────────────────────────────────

    def build_exit_place_fn(
        self,
        sym_a:      str,
        exchange_a: str,
        side_a:     str,
        sym_b:      str,
        exchange_b: str,
        side_b:     str,
        beta_ab:    float,  # qty_b / qty_a for the open position
    ) -> Callable[[str, str, float], str]:
        """Return a place_fn for a combo exit (signal exit or stoploss).

        The ``qty_or_notional`` argument is an integer contract count for leg A.
        Leg B is derived as ``round(qty_a * beta_ab)``.
        """
        adapter = self._adapter
        _sym_a = sym_a; _exch_a = exchange_a; _side_a = side_a
        _sym_b = sym_b; _exch_b = exchange_b; _side_b = side_b
        _beta  = beta_ab

        def _place(asset: str, side: str, q_a: float) -> str:
            q_b = max(1, round(q_a * _beta))
            log.debug(
                "exit_place_fn: %s %s q_a=%d  %s %s q_b=%d",
                _sym_a, _side_a, int(max(1, round(q_a))),
                _sym_b, _side_b, q_b,
            )
            return adapter.place_spread_combo_order(
                _sym_a, _exch_a, _side_a, int(max(1, round(q_a))),
                _sym_b, _exch_b, _side_b, q_b,
            )

        return _place

    # ── single-leg exit ───────────────────────────────────────────────────

    def build_single_leg_place_fn(
        self,
        symbol:   str,
        exchange: str,
    ) -> Callable[[str, str, float], str]:
        """Return a place_fn for a single-leg market order (one-sided close)."""
        adapter = self._adapter

        def _place(asset: str, side: str, qty: float) -> str:
            return adapter.place_market_order(
                symbol=asset, exchange=exchange, side=side, qty=qty
            )

        return _place

    # ── roll (calendar spread) ────────────────────────────────────────────

    def build_roll_place_fn(
        self,
        old_contract,       # qualified ib_insync.Future (expiring)
        new_contract,       # qualified ib_insync.Future (next month)
        close_side: str,    # "SELL" if long expiring leg, "BUY" if short
        symbol:     str,    # just for logging
        exchange:   str,
    ) -> Callable[[str, str, float], str]:
        """Return a place_fn for a calendar-spread (BAG) roll order.

        The ``qty_or_notional`` arg from TwapExecutor is the number of
        contracts to roll (fixed qty, not notional — roll uses mode="exit").
        """
        adapter = self._adapter
        _old = old_contract; _new = new_contract
        _close_side = close_side; _sym = symbol; _exch = exchange

        def _place(asset: str, side: str, qty: float) -> str:
            log.debug(
                "roll_place_fn: %s roll qty=%d  close_side=%s",
                _sym, int(max(1, round(qty))), _close_side,
            )
            return adapter.place_roll_combo_order(
                old_contract = _old,
                new_contract = _new,
                close_side   = _close_side,
                qty          = max(1, int(round(qty))),
            )

        return _place
