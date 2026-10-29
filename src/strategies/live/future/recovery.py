"""WFALiveFutureStrategyRecovery — restart recovery hooks mixin.

This module contains:
  * _reconcile_executing_signal — wire place_fn for TWAPs executing at shutdown
  * _finalize_exit            — clear DB state after exit TWAP completes
"""

from __future__ import annotations

import logging


log = logging.getLogger(__name__)


class WFALiveFutureStrategyRecovery:
    """Recovery hooks for futures live strategy."""

    # ── restart recovery: re-fire executing TWAP signals ──────────────────

    def _reconcile_executing_signal(self, sig: dict) -> None:
        """Wire the adapter place_fn for a TWAP that was executing at shutdown.

        Called after executor.resume_from_store() has already loaded all running
        twap_state rows into _active with their DB progress (slices_done,
        executed_qty).  This method **only wires place_fn** so that tick_one()
        can fire remaining slices on the next 5-min bar — no orders are placed
        here and no slice counters are reset.

        Entry signals
        -------------
        If no position exists in DB the entry was never confirmed; mark failed
        so the strategy can re-enter cleanly on the next daily bar.

        Exit / stoploss signals
        -----------------------
        If no position exists the exit completed before the crash; mark
        completed.  Otherwise wire place_fn for the open leg(s).
        """
        sig_id    = sig["id"]
        reason    = sig.get("reason", "")
        direction = int(sig.get("direction", 1))
        qty_a_sig = float(sig.get("qty_a", 0.0))
        qty_b_sig = float(sig.get("qty_b", 0.0))

        sym_a = self.config.instrument_id_a.split(".")[0]
        sym_b = self.config.instrument_id_b.split(".")[0]
        ex_a  = self._exchange_a
        ex_b  = self._exchange_b

        if reason == "entry":
            if not self._tranches:
                log.warning(
                    "[%s] Reconcile: entry signal %d but no position in DB — "
                    "crash before position write; marking failed.",
                    self._sid, sig_id,
                )
                self._store.update_signal_status(sig_id, "failed", "no_position_on_restart")
                return
            side_a   = "BUY"  if direction > 0 else "SELL"
            side_b   = "SELL" if direction > 0 else "BUY"
            beta_ab  = qty_b_sig / qty_a_sig if qty_a_sig > 1e-10 else 1.0
            fallback = float(self._tranches[0].get("price_a", 1.0)) or 1.0
            place_fn = self._order_exec.build_entry_place_fn(
                sym_a, ex_a, side_a, sym_b, ex_b, side_b,
                beta_ab=beta_ab, fallback_price_a=fallback,
            )
            wired = self._executor.set_place_fn(sig_id, "AB", place_fn)
            log.info(
                "[%s] Reconcile: entry sig=%d — place_fn %s for leg AB "
                "(remaining slices will fire on next 5-min bar).",
                self._sid, sig_id,
                "wired" if wired else "NOT FOUND in _active (may already be complete)",
            )
        else:
            # exit / stop_loss / max_holding_period / rollover
            if not self._tranches:
                log.info(
                    "[%s] Reconcile: exit signal %d (reason=%s) but no position — "
                    "marking completed.",
                    self._sid, sig_id, reason,
                )
                self._store.update_signal_status(sig_id, "completed")
                return

            # Re-register as pending exit so DB cleanup fires when TWAP finishes.
            self._pending_exits.add(sig_id)

            net_a   = self._net_qty_a
            net_b   = self._net_qty_b
            close_a = abs(net_a)
            close_b = abs(net_b)
            side_a  = "SELL" if net_a > 0.0 else "BUY"
            side_b  = "SELL" if net_b > 0.0 else "BUY"

            # Combo leg (both legs exit together — most common path).
            if close_a > 1e-10 and close_b > 1e-10:
                place_fn = self._order_exec.build_exit_place_fn(
                    sym_a, ex_a, side_a, sym_b, ex_b, side_b,
                    beta_ab=close_b / close_a,
                )
                wired = self._executor.set_place_fn(sig_id, "AB", place_fn)
                if wired:
                    log.info(
                        "[%s] Reconcile: exit sig=%d — place_fn wired for combo leg AB.",
                        self._sid, sig_id,
                    )

            # Single-leg paths (edge case: only one leg carries a position).
            if close_a > 1e-10:
                ok = self._executor.set_place_fn(
                    sig_id, "A",
                    self._order_exec.build_single_leg_place_fn(sym_a, ex_a),
                )
                if ok:
                    log.info(
                        "[%s] Reconcile: exit sig=%d — place_fn wired for leg A.",
                        self._sid, sig_id,
                    )
            if close_b > 1e-10:
                ok = self._executor.set_place_fn(
                    sig_id, "B",
                    self._order_exec.build_single_leg_place_fn(sym_b, ex_b),
                )
                if ok:
                    log.info(
                        "[%s] Reconcile: exit sig=%d — place_fn wired for leg B.",
                        self._sid, sig_id,
                    )

            log.info(
                "[%s] Reconcile: exit sig=%d reason=%s net_a=%.2f net_b=%.2f "
                "— remaining slices will fire on next 5-min bar.",
                self._sid, sig_id, reason, net_a, net_b,
            )

    def _finalize_exit(self, signal_id: int) -> None:
        """Clear DB positions and release locks after the exit TWAP completes.

        Called by the runner when the executor's on_complete_callback fires for
        a signal belonging to this strategy.  Idempotent.
        """
        if signal_id not in self._pending_exits:
            log.debug("[%s] _finalize_exit: signal %d not in pending — already handled or entry.", self._sid, signal_id)
            return
        self._pending_exits.discard(signal_id)

        sym_a = self.config.instrument_id_a.split(".")[0]
        sym_b = self.config.instrument_id_b.split(".")[0]
        self._store.clear_position(self._sid, sym_a)
        self._store.clear_position(self._sid, sym_b)
        self._store.release_lock(sym_a, self._sid)
        self._store.release_lock(sym_b, self._sid)
        log.info("[%s] _finalize_exit: DB cleared for signal %d.", self._sid, signal_id)
