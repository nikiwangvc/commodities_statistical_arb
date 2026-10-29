"""Async orchestrator for the IB/TWAP futures live trading branch."""
from __future__ import annotations

import asyncio
import logging
import os
import signal
from typing import Any

log = logging.getLogger(__name__)

from src.runners.common.base import _resolve, PortfolioNavMonitor, _build_strategy_config
from .daily_handler import _DailyBarMixin
from .cleanup import _CleanupMixin


class FutureLiveOrchestrator(_DailyBarMixin, _CleanupMixin):
    """Async orchestrator for the IB/TWAP futures live trading branch."""

    def __init__(
        self,
        lags_cfg: dict,
        params: dict,
        live_cfg: dict,
        store,
        adapter,
        monitor_dir: str,
    ) -> None:
        """Initialise the orchestrator (no IB calls here)."""
        self._lags_cfg = lags_cfg
        self._params = params
        self._live_cfg = live_cfg
        self._store = store
        self._adapter = adapter
        self._monitor_dir = monitor_dir

        self._nav_csv = os.path.join(monitor_dir, "portfolio_nav.csv")
        self.strategies: list = []
        self._managers: dict = {}
        self._executor: Any = None
        self._nav_monitor: PortfolioNavMonitor | None = None
        self._stop_event = asyncio.Event()

        self._sym_exchange = self._build_symbol_exchange_mapping(lags_cfg, live_cfg)
        self._alias_to_base = self._detect_back_month_aliases(self._sym_exchange)

        self._check_roll_and_dispatch: Any = None
        self._last_daily_date: dict[str, str] = {}
        self._last_close: dict[str, float] = {}

    def _build_symbol_exchange_mapping(self, lags_cfg: dict, live_cfg: dict) -> dict[str, str]:
        sym_exchange: dict[str, str] = {}
        for lag_data in lags_cfg.values():
            assets = lag_data.get("Assets", [])
            ex_a = lag_data.get("exchange_a", live_cfg.get("default_exchange", "CME"))
            ex_b = lag_data.get("exchange_b", live_cfg.get("default_exchange", "CME"))
            if len(assets) >= 2:
                for sym, ex in ((assets[0], ex_a), (assets[1], ex_b)):
                    if sym in sym_exchange and sym_exchange[sym] != ex:
                        log.error("Symbol %s mapped to conflicting exchanges (%s vs %s); keeping %s", sym, sym_exchange[sym], ex, sym_exchange[sym])
                    else:
                        sym_exchange[sym] = ex
        return sym_exchange

    def _detect_back_month_aliases(self, sym_exchange: dict[str, str]) -> dict[str, str]:
        alias_to_base: dict[str, str] = {}
        for sym in list(sym_exchange):
            if sym.endswith("2"):
                base = sym[:-1]
                if base in sym_exchange:
                    alias_to_base[sym] = base
                    del sym_exchange[sym]
        if alias_to_base:
            log.info("Back-month aliases: %s", ", ".join(f"{a}->{b}" for a, b in alias_to_base.items()))
        return alias_to_base

    async def build(self) -> None:
        from src.strategies.live.future.strategy import WFALiveFutureStrategy
        from src.engine.execution.twap import TwapExecutor
        from src.runners.future.manager import build_managers_and_series

        self._executor = TwapExecutor(store=self._store)

        tmp_dir = _resolve(None, "data/tmp")
        self._managers, series_map = await build_managers_and_series(
            self._adapter, self._sym_exchange, tmp_dir, self._live_cfg,
            store=self._store,
            alias_to_base=self._alias_to_base,
        )
        self._build_and_warm_strategies(series_map)
        self._persist_initial_contract_state()
        self._initialize_last_daily_date()
        self._install_roll_handling_and_monitor()

    def _build_and_warm_strategies(self, series_map: dict) -> None:
        from src.strategies.live.future.strategy import WFALiveFutureStrategy
        from src.analysis.zscore_chart import write_zscore_json, make_chart_renderer

        for lag_name, lag_data in self._lags_cfg.items():
            assets = lag_data.get("Assets", [])
            ex_a = lag_data.get("exchange_a", self._live_cfg.get("default_exchange", "CME"))
            ex_b = lag_data.get("exchange_b", self._live_cfg.get("default_exchange", "CME"))

            cfg = _build_strategy_config(lag_name, lag_data, self._params, self._live_cfg, "future")
            strategy = WFALiveFutureStrategy(
                config=cfg,
                store=self._store,
                executor=self._executor,
                adapter=self._adapter,
                strategy_id=lag_name,
                exchange_a=ex_a,
                exchange_b=ex_b,
            )
            strategy._reconcile()

            df_a = series_map.get(assets[0]) if len(assets) >= 1 else None
            if len(assets) >= 2:
                sym_b = assets[1]
                df_b = series_map.get(f"{self._alias_to_base[sym_b]}_back_series") if sym_b in self._alias_to_base else series_map.get(sym_b)
            else:
                df_b = None

            if df_a is not None and df_b is not None:
                strategy.seed_price_buffers(df_a, df_b, monitor_dir=self._monitor_dir)
                if strategy._is_beta is not None:
                    try:
                        write_zscore_json(strategy, self._monitor_dir, self._store)
                    except Exception:
                        log.exception("[%s] write_zscore_json (startup) failed — continuing.", lag_name)
                    strategy._chart_renderer = make_chart_renderer(strategy, self._monitor_dir, self._store)

            self.strategies.append(strategy)
            log.info("Registered future strategy: %s  (%s)", lag_name, assets)

    def _persist_initial_contract_state(self) -> None:
        for sym, mgr in self._managers.items():
            if mgr.current_front is not None:
                self._store.save_contract_state(
                    symbol=sym,
                    local_symbol=getattr(mgr.current_front, "localSymbol", ""),
                    expiry=getattr(mgr.current_front, "lastTradeDateOrContractMonth", ""),
                )

    def _initialize_last_daily_date(self) -> None:
        _series_end: dict[str, str] = {}
        for strat in self.strategies:
            lpd = getattr(strat, "_last_processed_date", None)
            if lpd is None:
                continue
            lpd_str = lpd.isoformat() if hasattr(lpd, "isoformat") else str(lpd)[:10]
            sym_a = strat.config.instrument_id_a.split(".")[0]
            sym_b = strat.config.instrument_id_b.split(".")[0]
            for _sym in (sym_a, sym_b):
                base = self._alias_to_base.get(_sym, _sym)
                if base not in _series_end or lpd_str > _series_end[base]:
                    _series_end[base] = lpd_str
                if base in self._managers and (
                    self._managers[base]._last_roll_date is None
                    or lpd > self._managers[base]._last_roll_date
                ):
                    import datetime as _dt
                    self._managers[base]._last_roll_date = _dt.date.fromisoformat(lpd_str)
        self._last_daily_date = dict(_series_end)

    def _install_roll_handling_and_monitor(self) -> None:
        from src.runners.future.roll import make_roll_handlers

        self._check_roll_and_dispatch = make_roll_handlers(
            self._managers, self.strategies, self._adapter,
            self._sym_exchange, self._alias_to_base, self._store,
        )
        self._executor.on_complete_callback = self._on_twap_complete

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, self._handle_signal)
            except (NotImplementedError, OSError):
                pass

        self._nav_monitor = PortfolioNavMonitor(self._nav_csv, self.strategies)

    async def run(self) -> None:
        await self._subscribe_daily_poll()

        log.info(
            "Live system running — daily-bar poll every 5 min; "
            "TWAP/stoploss on intraday ticks, roll/dispatch on new daily close.  "
            "Ctrl-C to stop."
        )
        try:
            await self._stop_event.wait()
        except KeyboardInterrupt:
            log.info("KeyboardInterrupt — stopping.")
