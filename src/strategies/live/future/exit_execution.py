"""WFALiveFutureStrategyExitExecution — exit TWAP execution mixin.

This module contains:
  * _do_exit_all      — fire TWAP exit immediately on signal bar
  * _execute_twap_exit — build and schedule exit TWAP
"""

from __future__ import annotations

import logging

from src.engine.execution.order import (
    TASK_SIGNAL_CLOSE, TASK_STOPLOSS,
)


log = logging.getLogger(__name__)


class WFALiveFutureStrategyExitExecution:
    """Exit TWAP execution for futures live strategy."""

    # ── T1: exit TWAP ─────────────────────────────────────────────────────

    def _do_exit_all(
        self,
        price_a: float,
        price_b: float,
        date_val,
        z:       float,
        reason:  str,
    ) -> None:
        """Fire TWAP exit immediately on the daily bar that generated the signal.

        Before scheduling the exit TWAP, cancel any in-progress entry TWAP for
        this strategy.  Without this, a stoploss that fires while an entry TWAP
        is still executing would leave both an entry and an exit TWAP in the
        executor simultaneously — tick_one() would fire the entry slice first
        (insertion order), causing the system to buy MORE while trying to sell.
        """
        sig_id = self._current_exit_sig_id  # set by WFALiveStrategyBase._exit_all
        if sig_id is None:
            log.error("[%s] _do_exit_all: no current_exit_sig_id", self._sid)
            return

        # Cancel any in-progress entry TWAP owned by this strategy so we
        # don't keep buying after the exit signal fires.
        if self._current_entry_sig_id is not None:
            for _leg in ("AB", "A", "B"):
                _key = (self._current_entry_sig_id, _leg)
                if _key in self._executor._active:
                    log.info(
                        "[%s] Cancelling in-progress entry TWAP "
                        "(sig=%d leg=%s) before scheduling %s exit.",
                        self._sid, self._current_entry_sig_id, _leg, reason,
                    )
                    self._executor.cancel(self._current_entry_sig_id, _leg)

        log.info(
            "[%s] Exit triggered: sig=%d reason=%s z=%.3f",
            self._sid, sig_id, reason, z,
        )
        self._execute_twap_exit(sig_id, price_a, price_b, reason)

    def _execute_twap_exit(
        self,
        sig_id:    int,
        price_a:   float,
        price_b:   float,
        reason:    str,
    ) -> None:
        """T1: submit TWAP MKT orders to close all open legs."""
        sym_a = self.config.instrument_id_a.split(".")[0]
        sym_b = self.config.instrument_id_b.split(".")[0]
        ex_a  = self._exchange_a
        ex_b  = self._exchange_b

        self._store.update_signal_status(sig_id, "executing")

        close_a = abs(self._net_qty_a)
        close_b = abs(self._net_qty_b)
        have_a  = close_a > 1e-10
        have_b  = close_b > 1e-10

        # Determine task_type from reason
        task_type = TASK_STOPLOSS if reason == "stop_loss" else TASK_SIGNAL_CLOSE

        if have_a and have_b:
            side_a = "SELL" if self._net_qty_a > 0.0 else "BUY"
            side_b = "SELL" if self._net_qty_b > 0.0 else "BUY"
            n_a, _ = self._twap_slices(close_a, price_a)
            n_b, _ = self._twap_slices(close_b, price_b)
            n_slices = max(n_a, n_b)

            beta_ab  = close_b / close_a
            place_fn = self._order_exec.build_exit_place_fn(
                sym_a, ex_a, side_a,
                sym_b, ex_b, side_b,
                beta_ab = beta_ab,
            )

            self._executor.schedule(
                signal_id    = sig_id,
                leg          = "AB",
                asset        = sym_a,
                side         = side_a,
                total_qty    = close_a,
                n_slices     = n_slices,
                interval_sec = self.config.twap_interval_sec,
                place_fn     = place_fn,
                task_type    = task_type,
            )
        else:
            # One-sided close (edge case: only one leg carries a position).
            if have_a:
                side_a = "SELL" if self._net_qty_a > 0.0 else "BUY"
                n_a, _ = self._twap_slices(close_a, price_a)
                self._executor.schedule(
                    signal_id    = sig_id,
                    leg          = "A",
                    asset        = sym_a,
                    side         = side_a,
                    total_qty    = close_a,
                    n_slices     = n_a,
                    interval_sec = self.config.twap_interval_sec,
                    place_fn     = self._order_exec.build_single_leg_place_fn(sym_a, ex_a),
                    task_type    = task_type,
                )
            if have_b:
                side_b = "SELL" if self._net_qty_b > 0.0 else "BUY"
                n_b, _ = self._twap_slices(close_b, price_b)
                self._executor.schedule(
                    signal_id    = sig_id,
                    leg          = "B",
                    asset        = sym_b,
                    side         = side_b,
                    total_qty    = close_b,
                    n_slices     = n_b,
                    interval_sec = self.config.twap_interval_sec,
                    place_fn     = self._order_exec.build_single_leg_place_fn(sym_b, ex_b),
                    task_type    = task_type,
                )

        log.info("[%s] T1 exit executing: sig=%d reason=%s task_type=%s",
                 self._sid, sig_id, reason, task_type)

        # Register this signal for deferred DB cleanup.  Positions/locks are
        # cleared only when the TWAP executor fires on_complete_callback.
        self._pending_exits.add(sig_id)
