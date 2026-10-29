"""Daily bar handling mixin for FutureLiveOrchestrator."""

from __future__ import annotations

import asyncio
import logging

log = logging.getLogger(__name__)


class _DailyBarMixin:
    async def _on_daily_bars(self, sym: str, bars: list[dict]) -> None:
        last_daily = self._last_daily_date.get(sym, "")
        log.info("[%s] Received daily bars: %d bars, last ts=%s, last_daily=%s",
                 sym, len(bars), bars[-1]["date"] if bars else "none", last_daily)
        if not self._adapter._ib or not self._adapter._ib.isConnected():
            log.info("[%s] daily-bar poll received but IB is NOT connected — skipping.", sym)
            return
        if not bars:
            log.info("[%s] _on_daily_bars: empty bar list — skipping.", sym)
            return

        current_bar = bars[-1]
        self._last_close[sym] = float(current_bar["close"])

        closed_bars = bars[:-1]

        # ── Section A: new daily close ──
        if closed_bars and closed_bars[-1]["date"] > last_daily:
            await self._handle_new_daily_close(sym, closed_bars, current_bar)
            return  # skip intraday processing on close-detection cycle

        # ── Section B: intraday tick ──
        self._run_intraday_tick(sym, current_bar)

    async def _handle_new_daily_close(self, sym: str, closed_bars: list[dict], current_bar: dict) -> None:
        """Process a new daily close: roll if needed, dispatch to strategies, record NAV."""
        mgr = self._managers.get(sym)
        exchange = self._sym_exchange[sym]

        if mgr is not None and mgr.current_front is None:
            log.warning("[%s] No current_front contract — skipping roll/dispatch.", sym)
            return

        back_bars: list[dict] = []
        if mgr is not None and mgr.current_back is not None:
            try:
                back_bars = await self._adapter.get_daily_bars_async(
                    symbol=sym,
                    exchange=exchange,
                    contract=mgr.current_back,
                    lookback_days=5,
                )
            except Exception:
                log.exception("[%s] get_daily_bars_async (back) failed.", sym)

        back_by_date = {b["date"]: b for b in back_bars}
        fdate = closed_bars[-1]["date"]
        front_bar = closed_bars[-1]
        back_bar = back_by_date.get(fdate)
        if back_bar is None:
            log.warning("[%s] Back bar not available for date %s — skipping dispatch.", sym, fdate)
            return  # Wait for next poll when data might be synced

        log.info("[%s] Dispatching daily bar for date %s.", sym, fdate)
        self._check_roll_and_dispatch(sym, front_bar, back_bar)
        self._last_daily_date[sym] = fdate

        if self._nav_monitor is not None:
            try:
                self._nav_monitor.record()
            except Exception:
                log.exception("nav_monitor.record() failed (Section A)")

    def _run_intraday_tick(self, sym: str, current_bar: dict) -> None:
        """Process intraday 5-min bar: update strategies, fire TWAP slice, record NAV."""
        log.debug("[%s] No new daily close (last=%s) — running intraday tick.", sym, self._last_daily_date.get(sym, ""))

        for strat in self.strategies:
            sym_a = strat.config.instrument_id_a.split(".")[0]
            sym_b = strat.config.instrument_id_b.split(".")[0]
            if sym not in (sym_a, sym_b):
                continue

            mid_a = self._get_close(sym_a)
            mid_b = self._get_close(sym_b)
            try:
                strat.on_5min_bar(sym, current_bar, mid_a, mid_a, mid_b, mid_b)
            except Exception:
                log.exception("[%s] on_5min_bar error", strat._sid)

            self._log_strategy_heartbeat(strat, sym_a, sym_b, current_bar["date"])

        if self._executor is not None:
            try:
                self._executor.tick_one()
            except Exception:
                log.exception("executor.tick_one() failed during intraday tick")

        if self._nav_monitor is not None:
            try:
                self._nav_monitor.record()
            except Exception:
                log.exception("nav_monitor.record() failed")

    def _get_close(self, s: str) -> float:
        base = self._alias_to_base.get(s, s)
        close = self._last_close.get(base)
        if close is None:
            log.warning("[%s] No close price in _last_close for %s", base, s)
            return float("nan")
        return close

    def _log_strategy_heartbeat(self, strat, sym_a: str, sym_b: str, ts_str: str) -> None:
        mid_a = self._get_close(sym_a)
        mid_b = self._get_close(sym_b)
        if mid_a > 0 and mid_b > 0:
            from src.engine.data.math_utils import log_spread, zscore_frozen
            _sp = log_spread(mid_a, mid_b, strat._is_beta)
            z_last = zscore_frozen(_sp, strat._is_mu, strat._is_sigma)
        elif strat.rec_zscores:
            z_last = strat.rec_zscores[-1]
        else:
            z_last = float("nan")
        in_pos = bool(strat._tranches)
        pos_tag = (
            f"{'LONG' if strat._spread_dir > 0 else 'SHORT'} "
            f"net_a={strat._net_qty_a:+.0f} net_b={strat._net_qty_b:+.0f}"
        ) if in_pos else "FLAT"
        twap_owned = [
            e for e in strat._executor._active.values()
            if e.asset in (sym_a, sym_b)
        ]
        twap_tag = (
            "  ".join(
                f"{e.leg}:{e.slices_done}/{e.n_slices}({e.mode})"
                for e in twap_owned
            )
            if twap_owned else "none"
        )
        log.info(
            "[%s] 5m ts=%s z=%+.3f | %s | twap=%s | bars=%d",
            strat._sid, ts_str, z_last, pos_tag, twap_tag, strat._current_n,
        )

    def _make_daily_bars_cb(self, sym: str):
        def _on_done(fut: "asyncio.Future") -> None:
            exc = fut.exception()
            if exc is not None:
                log.error("[%s] daily-bar handler raised %s: %s", sym, type(exc).__name__, exc, exc_info=exc)

        def _cb(bar_list: list[dict]) -> None:
            fut = asyncio.ensure_future(self._on_daily_bars(sym, bar_list))
            fut.add_done_callback(_on_done)
        return _cb

    async def _subscribe_daily_poll(self) -> None:
        for sym, mgr in self._managers.items():
            exchange = self._sym_exchange[sym]
            if mgr.current_front is not None:
                try:
                    await self._adapter.subscribe_5min_bars_async(
                        symbol=sym,
                        exchange=exchange,
                        contract=mgr.current_front,
                        callback=self._make_daily_bars_cb(sym),
                        sub_key=f"{sym}_5min",
                    )
                except Exception:
                    log.exception("[%s] Failed to subscribe daily-bar poll.", sym)
        log.info("Subscribed daily-bar poll for %d symbols.", len(self._managers))
