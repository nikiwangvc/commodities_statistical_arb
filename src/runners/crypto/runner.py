import logging
import os
import threading
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger("live.crypto")

from src.runners.common.base import _resolve, _build_strategy_config, PortfolioNavMonitor
from src.storage.state_store import StateStore
from src.engine.execution.twap import TwapExecutor
from src.strategies.live.crypto.strategy import WFALiveCryptoStrategy
from src.hyperliquid.live_node import build_live_node
from src.hyperliquid.history import fetch_daily_closes


def run_crypto(lags_cfg: dict, params: dict, live_cfg: dict) -> None:
    """Run NautilusTrader-based crypto live orchestrator."""

    state_db = _resolve(live_cfg.get("state_db"), "data/crypto/live/state.db")
    monitor_dir = _resolve(live_cfg.get("monitor_dir"), "data/crypto/live/monitor")
    os.makedirs(os.path.dirname(state_db), exist_ok=True)

    store = StateStore(state_db, monitor_dir=monitor_dir)
    executor = TwapExecutor(store=store)

    nav_csv = os.path.join(monitor_dir, "portfolio_nav.csv")
    
    # Get Hyperliquid config before creating strategies
    hl_cfg = live_cfg.get("hyperliquid", {})
    testnet = bool(hl_cfg.get("testnet", False))
    in_sample = int(params.get("in_sample", 500))

    strategies: list[WFALiveCryptoStrategy] = []
    for lag_name, lag_data in lags_cfg.items():
        cfg = _build_strategy_config(lag_name, lag_data, params, live_cfg, "crypto")
        strategy = WFALiveCryptoStrategy(
            config=cfg,
            store=store,
            executor=executor,
            strategy_id=lag_name,
            hyperliquid_config=hl_cfg,
        )
        strategies.append(strategy)
        log.info("Registered crypto strategy: %s  (%s)", lag_name, lag_data.get("Assets"))

    for strategy in strategies:
        strategy.configure_eod_fetch(testnet=testnet, in_sample=in_sample)
        strategy.pre_start()
        sym_a = strategy.config.instrument_id_a.split("-")[0]
        sym_b = strategy.config.instrument_id_b.split("-")[0]

        # Always fetch history so we can replay gap bars on restart.
        log.info(
            "[%s] Fetching %d daily bars from Hyperliquid (%s, %s).",
            strategy._sid, in_sample, sym_a, sym_b,
        )
        df_a = fetch_daily_closes(sym_a, n_bars=in_sample, testnet=testnet)
        df_b = fetch_daily_closes(sym_b, n_bars=in_sample, testnet=testnet)

        if df_a.empty or df_b.empty:
            log.warning(
                "[%s] Could not fetch history for %s/%s — strategy will accumulate "
                "live bars before trading.",
                strategy._sid, sym_a, sym_b,
            )
            df_a = df_b = None
        else:
            if strategy._is_beta is None:
                log.info("[%s] First run — running Johansen via warmup_from_dataframe.", strategy._sid)
            else:
                log.info("[%s] DB params present (β=%.4f) — warmup guards prevent re-estimation.", strategy._sid, strategy._is_beta)
            strategy.warmup_from_dataframe(df_a, df_b)

        # Chart renderer (after warmup so β/μ/σ are set)
        if df_a is not None and df_b is not None:
            from src.analysis.zscore_chart import write_zscore_json, make_chart_renderer
            try:
                write_zscore_json(strategy, monitor_dir, store)
            except Exception:
                log.exception("[%s] write_zscore_json (startup) failed — continuing.", strategy._sid)
            strategy._chart_renderer = make_chart_renderer(strategy, monitor_dir, store)
        elif strategy._is_beta is not None:
            # Params exist from DB but we skipped the price fetch — still wire renderer
            from src.analysis.zscore_chart import make_chart_renderer
            strategy._chart_renderer = make_chart_renderer(strategy, monitor_dir, store)

    bar_interval_sec = live_cfg.get("bar_interval_sec", 300)  # default 5-min
    _stop_tick = threading.Event()
    nav_monitor = PortfolioNavMonitor(nav_csv, strategies)

    def _tick_loop() -> None:
        # Align to the next wall-clock 5-minute boundary before the first tick
        # (e.g. if we start at 05:00:12, sleep until 05:05:00 rather than
        # firing immediately at 05:00:12 and then at 05:05:12).
        _now = datetime.now(timezone.utc)
        _secs_into_period = (_now.minute % 5) * 60 + _now.second + _now.microsecond / 1e6
        _wait_first = (float(bar_interval_sec) - _secs_into_period) % float(bar_interval_sec)
        # If we're already within 5 s of a boundary, skip to the next one.
        if _wait_first < 5.0:
            _wait_first += float(bar_interval_sec)
        log.info(
            "5-min tick thread: waiting %.1f s until next boundary, then every %d s.",
            _wait_first, bar_interval_sec,
        )
        _stop_tick.wait(timeout=_wait_first)

        while not _stop_tick.is_set():
            now = datetime.now(timezone.utc)
            for strategy in strategies:
                try:
                    strategy.on_5min_tick(now)
                except Exception:
                    log.exception("5-min tick error for strategy %s", strategy._sid)
            try:
                nav_monitor.record()
            except Exception:
                log.exception("NAV monitor tick error (crypto)")
            _stop_tick.wait(timeout=float(bar_interval_sec))

    tick_thread = threading.Thread(target=_tick_loop, name="5min-tick", daemon=True)
    tick_thread.start()
    log.info("5-min tick thread started (interval=%ds).", bar_interval_sec)

    node = build_live_node(live_cfg=live_cfg, strategies=strategies, store=store, executor=executor)
    log.info("Starting LiveTradingNode with %d strategies.", len(strategies))
    try:
        node.run()
    except KeyboardInterrupt:
        log.info("KeyboardInterrupt — stopping node.")
    finally:
        _stop_tick.set()
        nav_monitor.close()
        node.stop()
        node.dispose()
        store.close()
        log.info("LiveTradingNode stopped cleanly.")
