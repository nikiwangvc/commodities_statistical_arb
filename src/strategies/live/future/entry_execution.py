"""WFALiveFutureStrategyEntryExecution — entry TWAP execution mixin.

This module contains:
  * _do_enter_tranche  — fire TWAP entry immediately on signal bar
  * _execute_twap_entry — build and schedule entry TWAP
"""

from __future__ import annotations

import logging

from src.engine.execution.order import TASK_SIGNAL_OPEN


log = logging.getLogger(__name__)


class WFALiveFutureStrategyEntryExecution:
    """Entry TWAP execution for futures live strategy."""

    # ── T1: entry TWAP ────────────────────────────────────────────────────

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
        """Fire TWAP entry immediately on the daily bar that generated the signal."""
        sig_id = self._current_entry_sig_id  # set by WFALiveStrategyBase._enter_tranche
        if sig_id is None:
            log.error("[%s] _do_enter_tranche: no current_entry_sig_id", self._sid)
            return
        log.info(
            "[%s] Entry triggered: sig=%d dir=%d qty_a=%.2f qty_b=%.2f z=%.3f",
            self._sid, sig_id, direction, qty_a, qty_b, z,
        )
        self._execute_twap_entry(sig_id, direction, qty_a, qty_b, price_a, price_b)

    def _execute_twap_entry(
        self,
        sig_id:    int,
        direction: int,
        qty_a:     float,
        qty_b:     float,
        price_a:   float,
        price_b:   float,
    ) -> None:
        """T1: submit TWAP MKT orders for both legs via IBAdapter.

        **Entry uses fixed-notional slicing**: the target USD notional per
        slice is fixed at schedule time (``total_notional_a / n_slices``).
        At each tick the place_fn queries the live market price to convert
        notional → contracts, so execution adapts to price moves between
        signal time and fill time.
        """
        sym_a  = self.config.instrument_id_a.split(".")[0]
        sym_b  = self.config.instrument_id_b.split(".")[0]
        side_a = "BUY"  if direction > 0 else "SELL"
        side_b = "SELL" if direction > 0 else "BUY"

        self._store.update_signal_status(sig_id, "executing")

        n_a, _ = self._twap_slices(qty_a, price_a)
        n_b, _ = self._twap_slices(qty_b, price_b)
        n_slices = max(n_a, n_b)

        beta_ab          = qty_b / qty_a if qty_a > 1e-10 else 1.0
        total_notional_a = qty_a * price_a  # USD notional to deploy across all slices

        place_fn = self._order_exec.build_entry_place_fn(
            sym_a, self._exchange_a, side_a,
            sym_b, self._exchange_b, side_b,
            beta_ab          = beta_ab,
            fallback_price_a = price_a,
        )

        self._executor.schedule(
            signal_id    = sig_id,
            leg          = "AB",
            asset        = sym_a,
            side         = side_a,
            total_qty    = total_notional_a,
            n_slices     = n_slices,
            interval_sec = self.config.twap_interval_sec,
            place_fn     = place_fn,
            mode         = "entry",
            task_type    = TASK_SIGNAL_OPEN,
        )
        log.info(
            "[%s] T1 entry executing (combo): sig=%d "
            "sym_a=%s/%s side_a=%s qty_a=%.2f notional=%.0f  "
            "sym_b=%s/%s side_b=%s qty_b=%.2f  slices=%d",
            self._sid, sig_id,
            sym_a, self._exchange_a, side_a, qty_a, total_notional_a,
            sym_b, self._exchange_b, side_b, qty_b, n_slices,
        )
