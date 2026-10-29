"""WFALiveStrategyBase — abstract live base adding persistence + TWAP coordination.

Extends WFAStrategyBase with:
  * SQLite state persistence (β/μ/σ, open positions, asset locks)
  * Asset-lock enforcement (prevents two strategies trading the same symbol)
  * Signal lifecycle management (generated → scheduled → executing → completed)
  * TWAP resume on restart
  * Monitor CSV append on every processed bar

Call sequence after __init__:
  strategy._reconcile()    — restore state from DB
  node.run() / event loop  — drives on_bar (and tick() for TWAP)
"""
from __future__ import annotations

import csv
import logging
import math
import os
from typing import Optional

from src.strategies.base.strategy import WFAStrategyBase, WFAStrategyConfig
from src.storage.state_store import StateStore
from src.engine.execution.twap import TwapExecutor

log = logging.getLogger(__name__)


class WFALiveStrategyBase(WFAStrategyBase):
    """Abstract live base: persistence + asset locks on top of WFAStrategyBase."""

    def __init__(
        self,
        config:      WFAStrategyConfig,
        store:       StateStore,
        executor:    TwapExecutor,
        strategy_id: str,          # lag name, e.g. "Lag1" — used as DB primary key
    ) -> None:
        super().__init__(config)
        self._store    = store
        self._executor = executor
        self._sid      = strategy_id  # short name used as DB key

        # Signal IDs propagated from _enter_tranche / _exit_all into
        # _do_enter_tranche / _do_exit_all so concrete classes don't need
        # to create duplicate signal rows.
        self._current_entry_sig_id: Optional[int] = None
        self._current_exit_sig_id:  Optional[int] = None

        # When True, _enter_tranche and _exit_all are no-ops (gap-bar replay).
        self._replay_mode: bool = False

    # ── TWAP sizing helper (shared by crypto and future) ─────────────────

    def _twap_slices(self, qty: float, price: float) -> tuple[int, float]:
        """Return (n_slices, slice_qty) based on notional-per-slice config."""
        notional = qty * price
        n = max(1, math.ceil(notional / self.config.twap_notional_per_slice))
        n = min(n, self.config.twap_n_slices)
        return n, qty / n

    # ── startup reconcile ────────────────────────────────────────────────

    def _reconcile(self) -> None:
        """On restart: restore the complete in-memory state from the DB.

        Order of operations:
          1. Reload β / μ / σ from estimation_state.
          2. Reload open positions → rebuild _tranches / _net_qty.
          3. Re-acquire asset locks for this strategy.
          4. Resume running TWAPs via executor.resume_from_store() + hook.
          5. Restore T0-scheduled signals (subclass hook).
        """
        # ── estimation parameters ────────────────────────────────────────
        est = self._store.load_estimation(self._sid)
        if est:
            self._is_beta    = est["beta"]
            self._is_mu      = est["mu"]
            self._is_sigma   = est["sigma"]
            self._johansen_ok = bool(est["johansen_ok"])
            self._current_n  = est["bar_count"]
            self._cooling_off     = bool(est.get("cooling_off", 0))
            self._cooldown_z_sign = int(est.get("cooldown_z_sign", 0))
            # Load half-life state
            self._current_halflife = est.get("current_halflife")
            self._has_sufficient_data_for_halflife = bool(est.get("halflife_sufficient_data", 0))
            self._halflife_is_mean_reverting = bool(est.get("halflife_mean_reverting", 0))
            self._halflife_alpha = est.get("halflife_alpha")
            log.info(
                "[%s] Reconcile: loaded estimation β=%.4f μ=%.4f σ=%.6f bars=%d cooling_off=%s halflife=%s",
                self._sid, self._is_beta, self._is_mu, self._is_sigma, self._current_n,
                self._cooling_off, self._current_halflife,
            )

        # ── restore last processed bar date from DB ──────────────────────────
        last_db_bar = self._store.get_last_bar_date(self._sid)
        log.info("[%s] Reconcile: last processed bar date from DB is %r", self._sid, last_db_bar)
        if last_db_bar is not None:
            try:
                import datetime as _dt
                self._last_processed_date = _dt.date.fromisoformat(last_db_bar)
            except Exception:
                log.info("[%s] Reconcile: failed to parse last processed bar date from DB — ignoring", self._sid)
                self._last_processed_date = None

        # ── open positions → rebuild tranches / net qty ──────────────────
        positions = self._store.get_positions(self._sid)
        if positions:
            # Cannot perfectly reconstruct individual tranches from DB.
            # Represent the whole open exposure as one synthetic tranche.
            net_a: float = 0.0
            net_b: float = 0.0
            sym_a = self.config.instrument_id_a.split(".")[0]

            for pos in positions:
                asset = pos["asset"].split(".")[0]   # strip venue suffix if any
                if asset == sym_a:
                    net_a = float(pos["qty"])
                else:
                    net_b = float(pos["qty"])

            direction = 1 if net_a > 0.0 else -1
            self._net_qty_a  = net_a
            self._net_qty_b  = net_b
            self._spread_dir = direction
            self._tranches = [{
                "direction": direction,
                "qty_a":  abs(net_a),
                "qty_b":  abs(net_b),
                "price_a": float(positions[0].get("entry_price", 0.0)),
                "price_b": float(positions[1].get("entry_price", 0.0)) if len(positions) > 1 else 0.0,
            }]
            self._open_date = positions[0].get("entry_date")

            # Re-acquire asset locks for this strategy.
            sym_b = self.config.instrument_id_b.split(".")[0]
            self._store.acquire_lock(sym_a, self._sid)
            self._store.acquire_lock(sym_b, self._sid)

            log.info(
                "[%s] Reconcile: restored position net_a=%.4f net_b=%.4f dir=%d",
                self._sid, net_a, net_b, direction,
            )

        # ── orphan cleanup: generated signals not yet persisted as scheduled ─
        # If the process crashed between upsert_signal(status="generated") and
        # the position/lock write that follows, the signal is permanently stuck.
        # Demote to "failed" so the strategy can enter fresh on the next bar.
        orphaned_generated = [
            sig for sig in self._store.get_pending_signals(self._sid)
            if sig["status"] == "generated"
        ]
        for sig in orphaned_generated:
            log.warning(
                "[%s] Reconcile: signal %d stuck in 'generated' — crash recovery: "
                "marking failed.",
                self._sid, sig["id"],
            )
            self._store.update_signal_status(sig["id"], "failed", "orphaned_restart")

        # ── orphan cleanup: rollover signals stuck in 'scheduled' ─────────
        # Rollover signals use status='scheduled' (not 'executing') and their
        # place_fn cannot be reconstructed from the DB on restart (requires
        # live contract objects).  Cancel any associated TWAP and mark failed
        # so the operator can verify the roll outcome in TWS.
        pending_rollover = [
            sig for sig in self._store.get_pending_signals(self._sid)
            if sig.get("status") == "scheduled" and sig.get("reason") == "rollover"
        ]
        for sig in pending_rollover:
            for _leg in ("A", "B", "AB"):
                _key = (sig["id"], _leg)
                if _key in self._executor._active:
                    self._executor.cancel(sig["id"], _leg)
            log.warning(
                "[%s] Reconcile: rollover signal %d stuck in 'scheduled' — "
                "place_fn cannot be reconstructed from DB.  "
                "Marking failed.  Verify roll completion in TWS.",
                self._sid, sig["id"],
            )
            self._store.update_signal_status(
                sig["id"], "failed", "rollover_restart_no_place_fn"
            )

        # ── resume in-flight TWAPs from DB ───────────────────────────────
        # Load all running twap_state rows back into _active (idempotent —
        # safe to call once per strategy; already-loaded entries are skipped).
        # place_fn is NOT wired here for crypto — it is wired lazily on the
        # first on_5min_tick() call so orders are never submitted before the
        # NautilusTrader node and exchange clients are fully ready.
        # Futures override _reconcile_executing_signal() and wire eagerly.
        self._executor.resume_from_store()

        # ── wire place_fn for signals that were executing at shutdown ─────
        # (futures only — crypto skips this via the no-op default below)
        executing = [
            sig for sig in self._store.get_pending_signals(self._sid)
            if sig["status"] == "executing"
        ]
        for sig in executing:
            log.info(
                "[%s] Reconcile: wiring TWAP place_fn for executing signal %d (reason=%s).",
                self._sid, sig["id"], sig.get("reason"),
            )
            self._reconcile_executing_signal(sig)

    def _reconcile_executing_signal(self, sig: dict) -> None:
        """Hook: re-fire TWAP for a signal that was executing at shutdown.

        Overridden by WFALiveFutureStrategy to reschedule entry/exit TWAP
        slices using the position and signal data already restored from DB.
        """
        pass

    # ── persist estimation updates ───────────────────────────────────────

    def _on_estimate_updated(self) -> None:
        if self._is_beta is None or self._is_mu is None or self._is_sigma is None:
            return
        self._store.save_estimation(
            strategy_id     = self._sid,
            beta            = self._is_beta,
            mu              = self._is_mu,
            sigma           = self._is_sigma,
            johansen_ok     = self._johansen_ok,
            bar_count       = self._current_n,
            cooling_off     = self._cooling_off,
            cooldown_z_sign = self._cooldown_z_sign,
            current_halflife = self._current_halflife,
            halflife_sufficient_data = self._has_sufficient_data_for_halflife,
            halflife_mean_reverting = self._halflife_is_mean_reverting,
            halflife_alpha = self._halflife_alpha,
        )

    # ── _enter_tranche: asset-lock + signal lifecycle ────────────────────

    def _enter_tranche(
        self,
        direction: int,
        qty_a:     float,
        qty_b:     float,
        date_val,
        z:         float,
        price_a:   float,
        price_b:   float,
    ) -> None:
        if self._replay_mode:
            return
        sym_a = self.config.instrument_id_a.split(".")[0]
        sym_b = self.config.instrument_id_b.split(".")[0]

        # Acquire both legs atomically — if either fails, release any partial lock.
        lock_a = self._store.acquire_lock(sym_a, self._sid)
        lock_b = self._store.acquire_lock(sym_b, self._sid)

        if not lock_a or not lock_b:
            if lock_a:
                self._store.release_lock(sym_a, self._sid)
            if lock_b:
                self._store.release_lock(sym_b, self._sid)
            log.warning(
                "[%s] Entry BLOCKED — asset lock conflict.  current_locks=%s",
                self._sid, self._store.get_locks(),
            )
            self._store.upsert_signal(
                strategy_id = self._sid,
                direction   = direction,
                z           = z,
                qty_a       = qty_a,
                qty_b       = qty_b,
                status      = "failed",
                reason      = "lock_conflict",
            )
            return

        # Create the signal row.  All concrete _do_enter_tranche implementations
        # must use self._current_entry_sig_id instead of creating their own row.
        self._current_entry_sig_id = self._store.upsert_signal(
            strategy_id = self._sid,
            direction   = direction,
            z           = z,
            qty_a       = qty_a,
            qty_b       = qty_b,
            status      = "generated",
            reason      = "entry",
        )

        # Delegate to WFAStrategyBase which calls _do_enter_tranche
        # then updates _tranches / _net_qty / rec_signals.
        super()._enter_tranche(direction, qty_a, qty_b, date_val, z, price_a, price_b)

        # Persist positions after the in-memory state has been updated.
        sym_a_key = self.config.instrument_id_a.split(".")[0]
        sym_b_key = self.config.instrument_id_b.split(".")[0]
        date_str  = str(date_val) if date_val is not None else ""
        self._store.upsert_position(
            strategy_id = self._sid,
            asset       = sym_a_key,
            qty         = self._net_qty_a,
            entry_price = price_a,
            entry_date  = date_str,
            signal_id   = self._current_entry_sig_id,
        )
        self._store.upsert_position(
            strategy_id = self._sid,
            asset       = sym_b_key,
            qty         = self._net_qty_b,
            entry_price = price_b,
            entry_date  = date_str,
            signal_id   = self._current_entry_sig_id,
        )

    # ── _exit_all: signal lifecycle + defer DB state cleanup ─────────────

    def _exit_all(
        self,
        price_a: float,
        price_b: float,
        date_val,
        z:       float,
        reason:  str,
    ) -> None:
        if self._replay_mode:
            return
        # Create the exit signal row before acting.
        self._current_exit_sig_id = self._store.upsert_signal(
            strategy_id = self._sid,
            direction   = -self._spread_dir if self._spread_dir != 0 else 0,
            z           = z,
            qty_a       = abs(self._net_qty_a),
            qty_b       = abs(self._net_qty_b),
            status      = "executing",
            reason      = reason,
        )

        # Delegate to WFAStrategyBase (calls _do_exit_all + clears in-memory state).
        super()._exit_all(price_a, price_b, date_val, z, reason)

        # NOTE: DB position/lock clearing is deferred until the TWAP exit completes.
        # Concrete subclasses register the signal_id in a pending-exits set and
        # call _finalize_exit(signal_id) when the executor fires the on_complete
        # callback.  This prevents orphan IB positions after a crash mid-exit.

        # Persist cooldown state set by _check_stop_loss_z (called inside _exit_all).
        if self._is_beta is not None:
            self._on_estimate_updated()

    def _finalize_exit(self, signal_id: int) -> None:
        """Clear DB positions and release locks after the exit TWAP is fully done.

        Called by the concrete subclass when the executor's on_complete_callback
        fires for an exit-type signal.  Idempotent — safe to call multiple times.
        """
        pass

    # ── monitoring CSV ───────────────────────────────────────────────────

    def _on_bar_processed(self, price_a: float, price_b: float, date_val) -> None:
        """Called at the end of every _process_wfa_bar().  Writes the monitor CSV."""
        # Calculate current half-life for monitoring
        if hasattr(self, '_calculate_current_halflife'):
            self._calculate_current_halflife()
        
        z = self.rec_zscores[-1] if self.rec_zscores else float("nan")
        self._write_monitor_row(str(date_val), price_a, price_b, z, bool(self._tranches))
        if self._is_beta is not None:
            self._on_estimate_updated()
        if self._chart_renderer is not None:
            try:
                self._chart_renderer()  # type: ignore[call-arg]
            except Exception:
                log.exception("[%s] _chart_renderer raised — skipping this bar.", self._sid)

    def _write_monitor_row(
        self,
        timestamp:   str,
        price_a:     float,
        price_b:     float,
        zscore:      float,
        in_position: bool,
    ) -> None:
        """Append one row to monitor_{strategy_id}.csv.

        Written every bar via the _on_bar_processed hook.
        """
        monitor_dir = self._store._monitor_dir
        if not monitor_dir:
            return
        os.makedirs(monitor_dir, exist_ok=True)
        path        = os.path.join(monitor_dir, f"monitor_{self._sid}.csv")
        write_header = not os.path.isfile(path)

        if self._current_n >= self.config.in_sample:
            oos_since = self._current_n - self.config.in_sample
            next_re   = (
                self.config.in_sample
                + (oos_since // self.config.out_of_sample + 1)
                * self.config.out_of_sample
            )
        else:
            next_re = self.config.in_sample

        def _fmt(v) -> str:
            return "" if v is None or (isinstance(v, float) and v != v) else str(v)

        with open(path, "a", newline="") as fh:
            w = csv.writer(fh)
            if write_header:
                w.writerow([
                    "timestamp", "price_a", "price_b",
                    "beta", "mu", "sigma",
                    "zscore", "in_position", "cooldown", "next_reestimate_bar",
                    "halflife_days",
                ])
            w.writerow([
                timestamp,
                _fmt(price_a), _fmt(price_b),
                _fmt(self._is_beta), _fmt(self._is_mu), _fmt(self._is_sigma),
                _fmt(zscore),
                int(in_position),
                int(self._cooling_off),
                next_re,
                _fmt(self._current_halflife),
            ])
