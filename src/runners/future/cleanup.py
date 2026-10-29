"""Shutdown and TWAP callback mixin for FutureLiveOrchestrator."""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger(__name__)


class _CleanupMixin:
    def _on_twap_complete(self, signal_id: int, task_type: str) -> None:
        """Called by TwapExecutor when a signal's last leg reaches 'done' status.

        For exit-type signals, delegates _finalize_exit() to the owning strategy.
        """
        sig = self._store.get_signal(signal_id)
        if sig is None:
            log.warning("_on_twap_complete: signal %d not found in store.", signal_id)
            return

        sid = sig.get("strategy_id", "")
        # Only exit types need deferred cleanup
        if task_type not in ("signal_close", "stoploss_close"):
            return

        for strat in self.strategies:
            if strat._sid == sid:
                try:
                    strat._finalize_exit(signal_id)
                except Exception:
                    log.exception("[%s] _finalize_exit failed for signal %d", sid, signal_id)
                break

    def _handle_signal(self, *_: Any) -> None:
        log.info("Shutdown signal received.")
        self._stop_event.set()

    async def shutdown(self, flatten_on_exit: bool = False) -> None:
        log.info("Shutting down — flushing state.")
        for strat in self.strategies:
            try:
                if flatten_on_exit:
                    log.info("[%s] flatten-on-exit: calling emergency_flatten()", strat._sid)
                    strat.emergency_flatten()
                else:
                    strat.shutdown()
            except Exception:
                log.exception("Error during strategy %s: %s",
                              "emergency_flatten" if flatten_on_exit else "shutdown",
                              strat._sid)
        if self._nav_monitor is not None:
            self._nav_monitor.close()
        self._adapter.disconnect()
        self._store.close()
        log.info("Shutdown complete.")
