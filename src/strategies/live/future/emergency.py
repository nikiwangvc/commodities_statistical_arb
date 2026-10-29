"""WFALiveFutureStrategyEmergency — emergency position flatten mixin.

This module contains:
  * emergency_flatten — immediate market order close of all positions
"""

from __future__ import annotations

import logging


log = logging.getLogger(__name__)


class WFALiveFutureStrategyEmergency:
    """Emergency flatten for futures live strategy."""

    def emergency_flatten(self) -> None:
        """Immediately close all open positions via direct market order.

        Use ONLY when you explicitly want to exit all trades and start fresh.
        Do NOT call this for routine restarts — use shutdown() instead.

        Sequence
        --------
        1. Cancel all remaining TWAP slices owned by this strategy
           (stops future unfilled slices; already-submitted IB orders may
           still fill — cancel them manually in TWS if needed).
        2. Place one immediate BAG combo market order to close both legs.
           Bypasses T0/T1 intentionally — there is no next bar.
        3. Clear DB position / locks ONLY after orders are confirmed
           submitted so a failed close stays visible on restart via
           _reconcile() (position row still present → state is restored).
        4. If order submission fails: logs CRITICAL and leaves DB intact.
        """
        # 1. Cancel remaining TWAP slices owned by this strategy.
        owned = {sig["id"] for sig in self._store.get_pending_signals(self._sid)}
        for key in list(self._executor._active.keys()):
            if key[0] in owned:
                self._executor.cancel(*key)

        # 2. Place immediate close order (if there is an open position).
        if not self._tranches:
            log.info("[%s] emergency_flatten: no open position.", self._sid)
            return

        sym_a   = self.config.instrument_id_a.split(".")[0]
        sym_b   = self.config.instrument_id_b.split(".")[0]
        qty_a   = self._net_qty_a
        qty_b   = self._net_qty_b
        close_a = abs(qty_a)
        close_b = abs(qty_b)
        side_a  = "SELL" if qty_a > 0.0 else "BUY"
        side_b  = "SELL" if qty_b > 0.0 else "BUY"

        sig_id = self._store.upsert_signal(
            strategy_id = self._sid,
            direction   = -self._spread_dir if self._spread_dir != 0 else 0,
            z           = float("nan"),
            qty_a       = close_a,
            qty_b       = close_b,
            status      = "executing",
            reason      = "emergency_flatten",
        )

        order_ok = False
        try:
            if close_a > 1e-10 and close_b > 1e-10:
                self._adapter.place_spread_combo_order(
                    sym_a, self._exchange_a, side_a, int(max(1, round(close_a))),
                    sym_b, self._exchange_b, side_b, int(max(1, round(close_b))),
                )
            elif close_a > 1e-10:
                self._adapter.place_market_order(sym_a, self._exchange_a, side_a, close_a)
            elif close_b > 1e-10:
                self._adapter.place_market_order(sym_b, self._exchange_b, side_b, close_b)
            order_ok = True
            log.info(
                "[%s] emergency_flatten: close order submitted — "
                "%s %.0f %s / %s %.0f %s",
                self._sid, side_a, close_a, sym_a, side_b, close_b, sym_b,
            )
        except Exception:
            log.critical(
                "[%s] emergency_flatten: FAILED to submit close order — "
                "CLOSE MANUALLY IN TWS!  pos_a=%.2f %s  pos_b=%.2f %s",
                self._sid, qty_a, sym_a, qty_b, sym_b,
            )
            self._store.update_signal_status(sig_id, "failed")

        # 3. Clear DB state only after orders are submitted successfully.
        if order_ok:
            self._store.update_signal_status(sig_id, "completed")
            self._store.clear_position(self._sid, sym_a)
            self._store.clear_position(self._sid, sym_b)
            self._store.release_lock(sym_a, self._sid)
            self._store.release_lock(sym_b, self._sid)
            # Clear in-memory position so any subsequent calls see no position.
            self._tranches.clear()
            self._net_qty_a  = 0.0
            self._net_qty_b  = 0.0
            self._spread_dir = 0
            log.info("[%s] emergency_flatten: position cleared.", self._sid)
