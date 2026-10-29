"""TWAP (Time-Weighted Average Price) executor for live trading.

Splits a single-leg order into N equally-sized time-sliced child orders.
The executor is driven by a periodic ``tick()`` call from the live event loop.

Design principles
-----------------
* **Crash-safe writes**: progress is written to StateStore *before* the
  adapter call so that a crash between writing and submitting can be safely
  detected on restart.  If the adapter call fails, the DB is rolled back to
  the pre-attempt state so the slice is retried on the next tick.

* **Per-entry adapters**: each ``_TwapEntry`` carries its own ``place_fn``
  callable so multiple strategies sharing one executor never interfere with
  each other's order routing.

* **Full restart recovery**: ``asset``, ``side`` are stored in the DB so
  ``resume_from_store()`` can reconstruct every active entry.  Strategies
  must then call ``set_place_fn()`` (via their ``_resume_twap_for_signal``
  hook) to wire up the exchange adapter before the first ``tick()`` fires.

Sizing rule
-----------
Each slice qty = remaining_qty / slices_left (rolling denominator ensures the
full position is always filled even after rounding).

Usage
-----
    executor = TwapExecutor(store=store)
    executor.resume_from_store()       # on startup

    # When a new trade signal fires:
    executor.schedule(
        signal_id=42, leg="A", asset="ES", side="BUY",
        total_qty=5, n_slices=5, interval_sec=60,
        place_fn=lambda asset, side, qty: ib.place_market_order(asset, "CME", side, qty),
    )

    # In the event loop (~every second):
    executor.tick()
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Callable, Optional

from src.storage.state_store import StateStore

log = logging.getLogger(__name__)


# ── in-memory TWAP entry ─────────────────────────────────────────────────────

class _TwapEntry:
    """One active TWAP leg.  Created by ``schedule()`` or ``resume_from_store()``."""

    __slots__ = (
        "signal_id", "leg", "asset", "side", "mode", "task_type",
        "total_qty", "executed_qty",
        "n_slices", "slices_done",
        "interval_sec", "next_slice_at",
        "place_fn",          # Callable[[asset, side, qty], order_id_str] | None
    )

    def __init__(
        self,
        signal_id:    int,
        leg:          str,
        asset:        str,
        side:         str,
        mode:         str,       # 'entry' | 'exit'
        task_type:    str,       # 'signal_open' | 'signal_close' | 'stoploss_close' | 'rollover'
        total_qty:    float,
        executed_qty: float,
        n_slices:     int,
        slices_done:  int,
        interval_sec: int,
        next_slice_at: datetime,
        place_fn:     Optional[Callable] = None,
    ) -> None:
        self.signal_id     = signal_id
        self.leg           = leg
        self.asset         = asset
        self.side          = side
        self.mode          = mode
        self.task_type     = task_type
        self.total_qty     = total_qty
        self.executed_qty  = executed_qty
        self.n_slices      = n_slices
        self.slices_done   = slices_done
        self.interval_sec  = interval_sec
        self.next_slice_at = next_slice_at
        self.place_fn      = place_fn

    @property
    def remaining_qty(self) -> float:
        return self.total_qty - self.executed_qty

    @property
    def slices_left(self) -> int:
        return self.n_slices - self.slices_done


# ── executor ─────────────────────────────────────────────────────────────────

class TwapExecutor:
    """Manages active TWAP schedules and fires child orders on tick()."""

    def __init__(self, store: StateStore) -> None:
        self._store  = store
        # key: (signal_id, leg)
        self._active: dict[tuple[int, str], _TwapEntry] = {}
        # callback(signal_id: int, task_type: str) invoked when a signal's last
        # leg transitions to "done".  Used by strategies to defer DB cleanup
        # (e.g. position clearing) until the TWAP exit is fully filled.
        self.on_complete_callback: Optional[Callable[[int, str], None]] = None

    # ── public API ────────────────────────────────────────────────────────

    def schedule(
        self,
        signal_id:    int,
        leg:          str,
        asset:        str,
        side:         str,        # "BUY" or "SELL"
        total_qty:    float,      # for exit: total contracts; for entry: total USD notional
        n_slices:     int,
        interval_sec: int,
        place_fn:     Optional[Callable] = None,  # (asset, side, qty_or_notional) -> order_id
        mode:         str = "exit",    # 'exit' = fixed qty slices; 'entry' = fixed notional slices
        task_type:    str = "signal_open",  # 'signal_open'|'signal_close'|'stoploss_close'|'rollover'
    ) -> None:
        """Register a new TWAP and persist it to StateStore.

        **Exit mode** (default): ``total_qty`` is the number of contracts to
        close.  Each slice sends ``remaining_qty / slices_left`` contracts so
        the full position is always filled even after rounding.

        **Entry mode**: ``total_qty`` is the target USD notional to deploy.
        Each slice targets ``total_qty / n_slices`` notional and passes that
        notional to ``place_fn``.  The place_fn closure is responsible for
        converting notional \u2192 contracts using the live market price at that
        instant, so each slice is sized at the actual prevailing price.

        ``place_fn`` signature: ``(asset: str, side: str, qty_or_notional: float)
        -> order_id_str``.
        """
        if total_qty <= 0 or n_slices < 1:
            log.warning(
                "schedule() ignored: total_qty=%.4f n_slices=%d", total_qty, n_slices
            )
            return

        now = datetime.now(UTC)
        entry = _TwapEntry(
            signal_id    = signal_id,
            leg          = leg,
            asset        = asset,
            side         = side,
            mode         = mode,
            task_type    = task_type,
            total_qty    = total_qty,
            executed_qty = 0.0,
            n_slices     = n_slices,
            slices_done  = 0,
            interval_sec = interval_sec,
            next_slice_at = now,     # fire first slice immediately
            place_fn     = place_fn,
        )
        # Persist before adding to memory — crash-safe.
        self._store.upsert_twap(
            signal_id    = signal_id,
            leg          = leg,
            asset        = asset,
            side         = side,
            total_qty    = total_qty,
            n_slices     = n_slices,
            interval_sec = interval_sec,
            mode         = mode,
            task_type    = task_type,
        )
        self._active[(signal_id, leg)] = entry
        log.info(
            "TWAP scheduled: signal=%d leg=%s asset=%s side=%s mode=%s task=%s "
            "qty=%.4f slices=%d interval=%ds",
            signal_id, leg, asset, side, mode, task_type, total_qty, n_slices, interval_sec,
        )

    def set_place_fn(self, signal_id: int, leg: str, place_fn: Callable) -> bool:
        """Wire an adapter callable to a resumed TWAP entry.

        Returns True if the entry was found; False if it isn't in _active.
        """
        entry = self._active.get((signal_id, leg))
        if entry is None:
            return False
        entry.place_fn = place_fn
        return True

    def tick_one(self) -> bool:
        """Fire exactly one TWAP slice from the first active entry that is ready.

        Designed to be called on every 5-min bar event instead of a fixed-
        interval timer.  The bar is the clock — no ``next_slice_at`` check is
        performed here (the caller decides when to fire).

        Prioritises entries in insertion order.  If a pending entry has no
        ``place_fn`` set yet it is skipped.

        Returns ``True`` if a slice was attempted (even if it failed and was
        rolled back), ``False`` if no active entry was ready to fire.
        """
        for key, entry in list(self._active.items()):
            if entry.slices_left <= 0:
                self._complete(key, entry)
                continue

            if entry.place_fn is None:
                log.warning(
                    "tick_one skipped: signal=%d leg=%s — no place_fn set yet",
                    entry.signal_id, entry.leg,
                )
                continue

            # ── compute slice quantity ────────────────────────────────────
            if entry.mode == "entry":
                slice_qty = entry.total_qty / entry.n_slices
            else:
                slice_qty = entry.remaining_qty / entry.slices_left

            prev_done = entry.slices_done
            prev_exec = entry.executed_qty
            entry.slices_done  += 1
            entry.executed_qty += slice_qty
            now = datetime.now(UTC)
            self._store.update_twap_progress(
                signal_id    = entry.signal_id,
                leg          = entry.leg,
                slices_done  = entry.slices_done,
                executed_qty = entry.executed_qty,
                next_slice_at = now.replace(microsecond=0).isoformat(),
                status       = "running",
            )

            try:
                order_id = entry.place_fn(entry.asset, entry.side, slice_qty)
                log.info(
                    "TWAP slice (tick_one): signal=%d leg=%s %s %.4f %s  "
                    "order_id=%s  (%d/%d)  mode=%s",
                    entry.signal_id, entry.leg,
                    entry.side, slice_qty, entry.asset,
                    order_id, entry.slices_done, entry.n_slices, entry.mode,
                )
            except Exception:
                log.exception(
                    "TWAP slice FAILED: signal=%d leg=%s qty=%.4f — rolling back",
                    entry.signal_id, entry.leg, slice_qty,
                )
                entry.slices_done  = prev_done
                entry.executed_qty = prev_exec
                self._store.update_twap_progress(
                    signal_id    = entry.signal_id,
                    leg          = entry.leg,
                    slices_done  = prev_done,
                    executed_qty = prev_exec,
                    status       = "running",
                )
                return True  # attempted; caller should not try again this bar

            if entry.slices_left <= 0:
                self._complete(key, entry)
            return True  # one slice fired; done for this bar

        return False  # nothing to fire

    # def tick(self) -> None:
    #     """Fire due TWAP slices.  Call periodically from the live event loop."""
    #     now = datetime.now(UTC)
    #     for key, entry in list(self._active.items()):
    #         if entry.slices_left <= 0:
    #             self._complete(key, entry)
    #             continue

    #         if now < entry.next_slice_at:
    #             continue

    #         if entry.place_fn is None:
    #             log.warning(
    #                 "TWAP tick skipped: signal=%d leg=%s — no place_fn set yet",
    #                 entry.signal_id, entry.leg,
    #             )
    #             continue

    #         # ── compute slice quantity ────────────────────────────────────
    #         # Entry mode: fixed notional per slice — live price conversion is
    #         # handled inside the place_fn closure.
    #         # Exit mode:  roll-down remaining contracts so the full position
    #         # is always closed even with integer rounding.
    #         if entry.mode == "entry":
    #             slice_qty = entry.total_qty / entry.n_slices
    #         else:
    #             slice_qty = entry.remaining_qty / entry.slices_left

    #         # ── pre-write progress (crash-safe intent record) ─────────────
    #         prev_done = entry.slices_done
    #         prev_exec = entry.executed_qty
    #         entry.slices_done  += 1
    #         entry.executed_qty += slice_qty
    #         self._store.update_twap_progress(
    #             signal_id    = entry.signal_id,
    #             leg          = entry.leg,
    #             slices_done  = entry.slices_done,
    #             executed_qty = entry.executed_qty,
    #             next_slice_at = now.replace(microsecond=0).isoformat(),
    #             status       = "running",
    #         )

    #         # ── submit order ──────────────────────────────────────────────
    #         try:
    #             order_id = entry.place_fn(entry.asset, entry.side, slice_qty)
    #             log.info(
    #                 "TWAP slice: signal=%d leg=%s %s %.4f %s  "
    #                 "order_id=%s  (%d/%d)  mode=%s",
    #                 entry.signal_id, entry.leg,
    #                 entry.side, slice_qty, entry.asset,
    #                 order_id, entry.slices_done, entry.n_slices, entry.mode,
    #             )
    #         except Exception:
    #             log.exception(
    #                 "TWAP slice FAILED: signal=%d leg=%s qty=%.4f — "
    #                 "rolling back, will retry next tick",
    #                 entry.signal_id, entry.leg, slice_qty,
    #             )
    #             # Roll back in-memory state.
    #             entry.slices_done  = prev_done
    #             entry.executed_qty = prev_exec
    #             # Roll back DB to match in-memory (pre-write = intent, not confirmed).
    #             self._store.update_twap_progress(
    #                 signal_id    = entry.signal_id,
    #                 leg          = entry.leg,
    #                 slices_done  = prev_done,
    #                 executed_qty = prev_exec,
    #                 status       = "running",
    #             )
    #             continue

    #         # Advance timer for next slice.
    #         entry.next_slice_at = now + timedelta(seconds=entry.interval_sec)

    #         if entry.slices_left <= 0:
    #             self._complete(key, entry)

    def cancel(self, signal_id: int, leg: str) -> None:
        """Cancel a pending TWAP (all remaining slices are dropped)."""
        key = (signal_id, leg)
        entry = self._active.pop(key, None)
        if entry is not None:
            self._store.update_twap_progress(
                signal_id    = signal_id,
                leg          = leg,
                slices_done  = entry.slices_done,
                executed_qty = entry.executed_qty,
                status       = "cancelled",
            )
            log.info(
                "TWAP cancelled: signal=%d leg=%s executed=%.4f / %.4f",
                signal_id, leg, entry.executed_qty, entry.total_qty,
            )

    def resume_from_store(self) -> None:
        """On restart, reload all running TWAPs from the DB.

        Each loaded entry has no ``place_fn``; strategies must call
        ``set_place_fn()`` (via their ``_resume_twap_for_signal`` hook)
        before the first ``tick()``.
        """
        rows = self._store.get_active_twaps()
        log.info("Resuming %d active TWAP(s) from store.", len(rows))
        for row in rows:
            key = (row["signal_id"], row["leg"])
            if key in self._active:
                continue  # already registered

            asset = row.get("asset", "")
            side  = row.get("side",  "")
            if not asset or not side:
                log.error(
                    "TWAP row (signal=%d, leg=%s) has no asset/side in DB — "
                    "cannot resume.  Entry will be skipped.",
                    row["signal_id"], row["leg"],
                )
                continue

            next_at_str = row.get("next_slice_at")
            try:
                next_at = (
                    datetime.fromisoformat(next_at_str).replace(tzinfo=UTC)
                    if next_at_str
                    else datetime.now(UTC)
                )
            except ValueError:
                next_at = datetime.now(UTC)

            entry = _TwapEntry(
                signal_id    = row["signal_id"],
                leg          = row["leg"],
                asset        = asset,
                side         = side,
                mode         = row.get("mode", "exit"),
                task_type    = row.get("task_type", "signal_open"),
                total_qty    = row["total_qty"],
                executed_qty = row["executed_qty"],
                n_slices     = row["n_slices"],
                slices_done  = row["slices_done"],
                interval_sec = row["interval_sec"],
                # Defer first tick by one interval so the system fully initialises
                # before firing any resumed slices.  Avoids flooding orders at startup.
                next_slice_at = datetime.now(UTC) + timedelta(seconds=row["interval_sec"]),
                place_fn     = None,  # set by strategy._resume_twap_for_signal
            )
            self._active[key] = entry
            log.info(
                "TWAP loaded: signal=%d leg=%s %s %s %.4f/%.4f slices %d/%d",
                row["signal_id"], row["leg"], asset, side,
                row["executed_qty"], row["total_qty"],
                row["slices_done"], row["n_slices"],
            )

    # ── internal ─────────────────────────────────────────────────────────

    def _complete(self, key: tuple[int, str], entry: _TwapEntry) -> None:
        self._active.pop(key, None)
        self._store.update_twap_progress(
            signal_id    = entry.signal_id,
            leg          = entry.leg,
            slices_done  = entry.slices_done,
            executed_qty = entry.executed_qty,
            status       = "done",
        )
        log.info(
            "TWAP completed: signal=%d leg=%s executed=%.4f",
            entry.signal_id, entry.leg, entry.executed_qty,
        )
        # Mark the parent signal completed if no other active legs remain.
        still_active = any(k[0] == entry.signal_id for k in self._active)
        if not still_active:
            self._store.update_signal_status(entry.signal_id, "completed")
            log.info("Signal completed: signal=%d", entry.signal_id)
            if self.on_complete_callback is not None:
                try:
                    self.on_complete_callback(entry.signal_id, entry.task_type)
                except Exception:
                    log.exception("on_complete_callback failed for signal=%d", entry.signal_id)
