"""Position/tranche management mixin for WFA strategies."""
from __future__ import annotations

import logging

from src.engine.data.math_utils import log_spread

log = logging.getLogger(__name__)


class PositionManagementMixin:
    """Mixin handling tranche entry/exit and in-memory position state."""
    
    # Expected attributes
    _tranches: list[dict]
    _net_qty_a: float
    _net_qty_b: float
    _spread_dir: int
    _open_date: any
    _is_beta: float | None
    rec_signals: list
    _current_n: int
    _beta_stale: bool
    
    config: any  # WFAStrategyConfig
    rec_dates: list
    
    # Expected methods (provided elsewhere in the MRO):
    # - _do_enter_tranche, _do_exit_all: abstract in base, implemented by subclass
    # - _estimate: provided by EstimationMixin
    # - log_spread: utility function imported from src.engine.data.math_utils

    def _enter_tranche(
        self,
        direction: int,
        qty_a: float,
        qty_b: float,
        date_val,
        z: float,
        price_a: float,
        price_b: float,
    ) -> None:
        """Update in-memory position state, then delegate to concrete hook."""
        self._do_enter_tranche(direction, qty_a, qty_b, date_val, z, price_a, price_b)

        self._tranches.append({
            "direction": direction,
            "qty_a": qty_a, "qty_b": qty_b,
            "price_a": price_a, "price_b": price_b,
        })
        self._spread_dir = direction
        if len(self._tranches) == 1:
            self._open_date = date_val

        if direction > 0:
            self._net_qty_a += qty_a
            self._net_qty_b -= qty_b
        else:
            self._net_qty_a -= qty_a
            self._net_qty_b += qty_b

        action = "long_spread" if direction > 0 else "short_spread"
        self.rec_signals.append({
            "date": date_val,
            "action": action,
            "z": z,
            "spread": log_spread(price_a, price_b, self._is_beta),
            "tranche": len(self._tranches),
        })

    def _exit_all(
        self,
        price_a: float,
        price_b: float,
        date_val,
        z: float,
        reason: str,
    ) -> None:
        """Delegate to concrete hook then clear all position state."""
        self._do_exit_all(price_a, price_b, date_val, z, reason)

        spread_val = log_spread(price_a, price_b, self._is_beta) if self._is_beta else float("nan")
        self.rec_signals.append({
            "date": date_val,
            "action": reason,
            "z": z,
            "spread": spread_val,
            "tranche": 0,
        })

        self._tranches.clear()
        self._net_qty_a = 0.0
        self._net_qty_b = 0.0
        self._spread_dir = 0
        self._open_date = None

        if self._beta_stale and self._current_n > 0:
            self._estimate(self._current_n)
            self._beta_stale = False
            log.info("Beta updated after position close at bar %d", self._current_n)
