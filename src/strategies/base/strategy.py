"""WFAStrategyBase — modular orchestrator using focused mixins.

Architecture
------------
  WFAStrategyBase (this file)
  ├── LifecycleMixin   — bar/quote handlers + WFA processing (_process_wfa_bar)
  ├── EstimationMixin  — Johansen test + OLS fallback
  ├── SignalMixin      — entry/exit signal logic + tranche management
  ├── StateMixin       — in-memory state variables
  └── Strategy (NautilusTrader)

Subclasses implement three execution hooks:
  _do_enter_tranche(...)
  _do_exit_all(...)
  _get_nav() -> float
"""
from __future__ import annotations

import logging
from abc import abstractmethod
from typing import Optional

import numpy as np
import pandas as pd

from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.data import Bar, BarSpecification, BarType, QuoteTick
from nautilus_trader.model.enums import AggregationSource, BarAggregation, PriceType
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.trading.strategy import Strategy

from .config import WFAStrategyConfig
from .lifecycle import LifecycleMixin
from .estimation import EstimationMixin
from .signals import SignalExecutionMixin
from .position import PositionManagementMixin
from .stop_loss import StopLossMixin
from .state import StateMixin

log = logging.getLogger(__name__)


class WFAStrategyBase(
    LifecycleMixin,
    EstimationMixin,
    SignalExecutionMixin,
    StopLossMixin,
    PositionManagementMixin,
    StateMixin,
    Strategy,
):
    """Modular WFA base: lifecycle, estimation, signals, state via mixins."""
    
    def __init__(self, config: WFAStrategyConfig) -> None:
        Strategy.__init__(self, config)
        
        # ── Instrument IDs and bar types ─────────────────────────────────
        self._iid_a = InstrumentId.from_str(config.instrument_id_a)
        self._iid_b = InstrumentId.from_str(config.instrument_id_b)
        daily_spec = BarSpecification(1, BarAggregation.DAY, PriceType.LAST)
        self._bar_type_a = BarType(self._iid_a, daily_spec, AggregationSource.EXTERNAL)
        self._bar_type_b = BarType(self._iid_b, daily_spec, AggregationSource.EXTERNAL)

        # ── Rolling price buffer ──────────────────────────────────────────
        self._prices_a: list[float] = []
        self._prices_b: list[float] = []

        # ── State variables (tranches, net qty, spread dir, prev_z, open_date)
        self._init_state()

        # ── IS estimation state ──────────────────────────────────────────
        self._is_beta: float | None = None
        self._is_mu: float | None = None
        self._is_sigma: float | None = None
        
        # ── Rolling half-life state ──────────────────────────────────────
        self._current_halflife: float | None = None
        self._has_sufficient_data_for_halflife: bool = False
        self._halflife_is_mean_reverting: bool = False
        self._halflife_alpha: float | None = None

        # ── Quote-tick mid prices ─────────────────────────────────────────
        self._last_mid_a: Optional[float] = None
        self._last_mid_b: Optional[float] = None

        # ── Deferred beta flag ────────────────────────────────────────────
        self._beta_stale = False
        self._current_n = 0
        self._johansen_ok = True

        # ── Recorded series (for charts/CSV) ─────────────────────────────
        self.rec_dates: list = []
        self.rec_prices_a: list = []
        self.rec_prices_b: list = []
        self.rec_spreads: list = []
        self.rec_zscores: list = []
        self.rec_equity: list = []
        self.rec_signals: list = []
        self.rec_windows: list = []

        # ── Cooldown ───────────────────────────────────────────────────────
        self._cooling_off = False
        self._cooldown_z_sign = 0

    # ─────────────────────────────────────── abstract execution hooks ──
    
    @abstractmethod
    def _do_enter_tranche(
        self,
        direction: int,
        qty_a: float,
        qty_b: float,
        date_val,
        z: float,
        price_a: float,
        price_b: float,
    ) -> None:
        """Place orders / persist signal for one entry tranche."""
        ...

    @abstractmethod
    def _do_exit_all(
        self,
        price_a: float,
        price_b: float,
        date_val,
        z: float,
        reason: str,
    ) -> None:
        """Place orders / update state to close all open positions."""
        ...

    @abstractmethod
    def _get_nav(self) -> float:
        """Return current account NAV in USD."""
        ...

    # ─────────────────────────────────────────────── record helper ──
    
    def _append_record(
        self,
        date_val,
        price_a: float,
        price_b: float,
        spread: float,
        z: float,
        equity: float,
    ) -> None:
        self.rec_dates.append(date_val)
        self.rec_prices_a.append(price_a)
        self.rec_prices_b.append(price_b)
        self.rec_spreads.append(spread)
        self.rec_zscores.append(z)
        self.rec_equity.append(equity)

    def _on_bar_processed(self, price_a: float, price_b: float, date_val) -> None:
        """Hook called after each bar is processed. Override in live strategies for CSV output."""
        pass
