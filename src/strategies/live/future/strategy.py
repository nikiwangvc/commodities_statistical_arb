"""WFALiveFutureStrategy — live futures strategy using IB via ib_insync.

Execution model
---------------
Signals are generated and TWAP orders are scheduled on the **same daily bar**
(no T0/T1 delay).  ``_do_enter_tranche`` / ``_do_exit_all`` call
``_execute_twap_entry`` / ``_execute_twap_exit`` immediately.

TWAP slices are then fired one-per-bar by ``on_5min_bar`` → ``executor.tick_one()``.

Restart recovery
----------------
``_reconcile()`` (from base) is called once at startup:
  1. Restores β/μ/σ and open positions from StateStore.
  2. Clears stale twap_state rows.
  3. Re-fires TWAP for any signal still marked 'executing' in DB via
     ``_reconcile_executing_signal()``.

TWAP sizing
-----------
  total_notional    = qty × price
  n_slices          = min(ceil(total_notional / twap_notional_per_slice), twap_n_slices)

Contract rolling
----------------
Call ``on_roll_event(leg, old_symbol, new_symbol)`` from the scheduler
(or from live_multi.py expiry check) when a front-month contract changes.
"""

from __future__ import annotations

import logging

from src.strategies.live.base.strategy import WFALiveStrategyBase
from src.strategies.base.strategy import WFAStrategyConfig
from src.storage.state_store import StateStore
from src.engine.execution.twap import TwapExecutor

# Mixin imports — kept explicit to avoid circular dependencies
from src.strategies.live.future.core import WFALiveFutureStrategyCore
from src.strategies.live.future.bars import WFALiveFutureStrategyBars
from src.strategies.live.future.entry_execution import WFALiveFutureStrategyEntryExecution
from src.strategies.live.future.exit_execution import WFALiveFutureStrategyExitExecution
from src.strategies.live.future.emergency import WFALiveFutureStrategyEmergency
from src.strategies.live.future.recovery import WFALiveFutureStrategyRecovery
from src.strategies.live.future.seeding import WFALiveFutureStrategySeeding


log = logging.getLogger(__name__)


class WFALiveFutureStrategy(
    WFALiveFutureStrategyCore,
    WFALiveFutureStrategyBars,
    WFALiveFutureStrategyEntryExecution,
    WFALiveFutureStrategyExitExecution,
    WFALiveFutureStrategyEmergency,
    WFALiveFutureStrategyRecovery,
    WFALiveFutureStrategySeeding,
    WFALiveStrategyBase,
):
    """Live futures strategy: same-bar TWAP scheduling + 5-min bar execution.

    The class body is intentionally minimal — all behaviour is provided by the
    mixins imported from this package.  The MRO places WFALiveStrategyBase
    last so base-class method resolution finds concrete hooks defined in the
    mixins.
    """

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
        super().__init__(config, store, executor, adapter, strategy_id, exchange_a, exchange_b)
