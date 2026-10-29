"""WFALiveFutureStrategyCore — core lifecycle + initialisation mixin.

This module contains:
  * __init__          — initialise adapter, exchanges, order executor, buffers
  * on_start          — reconcile state and log startup
  * on_stop           — no-op placeholder (actual cleanup via shutdown)
  * shutdown          — graceful stop preserving state for restart
  * _get_nav          — fetch account value from IB adapter
"""

from __future__ import annotations

import datetime as _dt
import logging
from typing import Optional

import pandas as pd

from src.strategies.base.strategy import WFAStrategyConfig
from src.storage.state_store import StateStore
from src.engine.execution.twap import TwapExecutor
from src.engine.execution.order import OrderExecutor


log = logging.getLogger(__name__)


class WFALiveFutureStrategyCore:
    """Core initialisation and lifecycle for futures live strategy."""

    def __init__(
        self,
        config:      WFAStrategyConfig,
        store:       StateStore,
        executor:    TwapExecutor,
        adapter,                    # IBAdapter instance
        strategy_id: str,
        exchange_a:  str = "CME",
        exchange_b:  str = "CME",
    ) -> None:
        super().__init__(config, store, executor, strategy_id)
        self._adapter    = adapter
        self._exchange_a = exchange_a
        self._exchange_b = exchange_b
        self._order_exec = OrderExecutor(adapter)

        # Pending signals (used by the NautilusTrader on_bar path only;
        # the futures live branch uses on_external_bar + on_5min_bar instead).
        self._pending_entry: Optional[dict] = None
        self._pending_exit:  Optional[dict] = None

        # on_external_bar buffering: hold latest bar per leg until both arrive.
        self._buf_bar_a: Optional[dict] = None
        self._buf_bar_b: Optional[dict] = None
        # De-duplication: skip dates already processed by on_external_bar.
        self._last_processed_date: Optional[_dt.date] = None

        # Seed DataFrames retained for chart initialisation after first estimate.
        self._seed_df_a: Optional[pd.DataFrame] = None
        self._seed_df_b: Optional[pd.DataFrame] = None
        # Monitor dir retained for chart initialisation (set by seed_price_buffers).
        self._monitor_dir: Optional[str] = None

        # Track exit signal IDs whose TWAP is still in flight.  DB positions
        # are cleared only when on_complete_callback fires for the signal.
        self._pending_exits: set[int] = set()

    # ── lifecycle ─────────────────────────────────────────────────────────

    def on_start(self) -> None:
        super().on_start()
        self._reconcile()
        log.info("[%s] WFALiveFutureStrategy started.", self._sid)

    def on_stop(self) -> None:
        # NautilusTrader lifecycle — not called in the futures live branch
        # (no LiveTradingNode).  Kept as a no-op so the base class hierarchy
        # stays intact; actual cleanup is done via shutdown().
        pass

    def shutdown(self) -> None:
        """Normal stop for restart / maintenance — preserves all state.

        Does NOT cancel orders, does NOT close positions.
        SQLite already holds every piece of state:
          β/μ/σ, open positions, TWAP progress (slices done + qty),
          asset locks, signal lifecycle rows.
        On the next start _reconcile() restores everything exactly and
        TWAP resumes from where it left off.

        Call this from live_multi.py's finally block for routine stops.
        For an intentional position close use emergency_flatten() instead.
        """
        log.info("[%s] Strategy stopped — full state preserved for restart.", self._sid)

    # ── NAV helper ─────────────────────────────────────────────────────────

    def _get_nav(self) -> float:
        try:
            return self._adapter.get_account_value()
        except Exception:
            log.exception("[%s] _get_nav failed", self._sid)
            return self.config.initial_cash
