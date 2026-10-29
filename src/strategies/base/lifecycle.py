"""Lifecycle mixin for WFA strategies — bar/quote handlers and WFA core."""
from __future__ import annotations

import logging
from typing import Optional

import pandas as pd

from nautilus_trader.model.data import Bar, BarType, QuoteTick
from nautilus_trader.model.identifiers import InstrumentId

from src.engine.data.math_utils import log_spread, zscore_frozen

log = logging.getLogger(__name__)


class LifecycleMixin:
    """Mixin handling bar/quote ticks and WFA processing logic."""
    
    # Expected attributes (set by other mixins / base class)
    _iid_a: InstrumentId
    _iid_b: InstrumentId
    _bar_type_a: BarType
    _bar_type_b: BarType
    _prices_a: list[float]
    _prices_b: list[float]
    _last_mid_a: Optional[float]
    _last_mid_b: Optional[float]
    rec_dates: list
    rec_prices_a: list
    rec_prices_b: list
    rec_signals: list
    rec_windows: list
    _tranches: list[dict]
    _net_qty_a: float
    _net_qty_b: float
    _spread_dir: int
    _open_date: any
    _prev_z: float
    _is_beta: float | None
    _is_mu: float | None
    _is_sigma: float | None
    _johansen_ok: bool
    _cooling_off: bool
    _cooldown_z_sign: int
    _current_n: int
    _beta_stale: bool
    
    config: any  # WFAStrategyConfig
    
    # Methods provided by base class (WFAStrategyBase) or other mixins:
    # _estimate (EstimationMixin), _execute_signal (SignalExecutionMixin),
    # _check_stop_loss_z (StopLossMixin), _append_record (base), _on_bar_processed (base),
    # _get_nav (abstract in base)
    
    def on_start(self) -> None:
        self.subscribe_bars(self._bar_type_a)
        self.subscribe_bars(self._bar_type_b)
        self.subscribe_quote_ticks(self._iid_a)
        self.subscribe_quote_ticks(self._iid_b)

    def on_stop(self) -> None:
        """Flatten open positions when the engine stops."""
        if not self._tranches:
            return
        bar_a = self.cache.bar(self._bar_type_a)
        bar_b = self.cache.bar(self._bar_type_b)
        if bar_a is not None and bar_b is not None:
            date_val = self.rec_dates[-1] if self.rec_dates else None
            self._exit_all(
                float(bar_a.close), float(bar_b.close),
                date_val, float("nan"), "end_of_backtest",
            )

    def on_quote_tick(self, tick: QuoteTick) -> None:
        """Check stop-loss on every quote tick."""
        if not self._tranches:
            return
        if self._is_beta is None or self._is_mu is None or self._is_sigma is None:
            return

        mid = (float(tick.bid_price) + float(tick.ask_price)) / 2.0
        if tick.instrument_id == self._iid_a:
            self._last_mid_a = mid
        elif tick.instrument_id == self._iid_b:
            self._last_mid_b = mid
        else:
            return

        if self._last_mid_a is None or self._last_mid_b is None:
            return
        if self._last_mid_a <= 0.0 or self._last_mid_b <= 0.0:
            return

        self._check_stop_loss_z(self._last_mid_a, self._last_mid_b, date_val=None)

    def on_bar(self, bar: Bar) -> None:
        if bar.bar_type != self._bar_type_a:
            return

        bar_b = self.cache.bar(self._bar_type_b)
        if bar_b is None:
            return

        price_a = float(bar.close)
        price_b = float(bar_b.close)

        if price_a <= 0.0 or price_b <= 0.0:
            return

        date_val = pd.Timestamp(bar.ts_event, unit="ns", tz="UTC").date()
        self._process_wfa_bar(price_a, price_b, date_val)

    def _process_wfa_bar(self, price_a: float, price_b: float, date_val) -> None:
        """Core WFA logic: roll prices, re-estimate at OOS boundaries, execute."""
        self._prices_a.append(price_a)
        self._prices_b.append(price_b)
        n = len(self._prices_a)

        oos_bar_idx = n - self.config.in_sample

        # ── warm-up ────────────────────────────────────────────────────────
        if oos_bar_idx < 0:
            nav = self._get_nav()
            self._append_record(date_val, price_a, price_b, float("nan"), float("nan"), nav)
            self._on_bar_processed(price_a, price_b, date_val)
            return

        self._current_n = n

        # ── (re-)estimate at OOS window boundaries ────────────────────────
        if oos_bar_idx % self.config.out_of_sample == 0:
            if self._tranches:
                self._beta_stale = True
                log.debug("Beta update deferred (in position) at bar %d", n)
            else:
                self._estimate(n)
                self._beta_stale = False
            self.rec_windows.append({
                "bar_idx": n - 1,
                "phase": "IS→OOS",
                "beta": self._is_beta,
                "mu": self._is_mu,
                "sigma": self._is_sigma,
            })

        nav = self._get_nav()
        if self._is_beta is None:
            self._append_record(date_val, price_a, price_b, float("nan"), float("nan"), nav)
            self._on_bar_processed(price_a, price_b, date_val)
            return

        spread = log_spread(price_a, price_b, self._is_beta)
        z = zscore_frozen(spread, self._is_mu, self._is_sigma)

        self._execute_signal(z, price_a, price_b, nav, date_val)
        self._prev_z = z

        self._append_record(date_val, price_a, price_b, spread, z, nav)
        self._on_bar_processed(price_a, price_b, date_val)
