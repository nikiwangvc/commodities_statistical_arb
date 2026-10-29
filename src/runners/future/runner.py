"""Live futures runner — public entrypoint.

Usage
-----
    from src.runners.future.runner import run_future

    asyncio.run(run_future(...))
"""
from __future__ import annotations

import asyncio
import logging
import os

log = logging.getLogger("live.future.runner")

from src.runners.common.base import _resolve
from .orchestrator import FutureLiveOrchestrator


async def _run_future_async(
    lags_cfg: dict, params: dict, live_cfg: dict, flatten_on_exit: bool = False,
) -> None:
    from src.storage.state_store import StateStore
    from src.brokers.ib.adapter import IBAdapter

    state_db = _resolve(live_cfg.get("state_db"), "data/future/live/state.db")
    monitor_dir = _resolve(live_cfg.get("monitor_dir"), "data/future/live/monitor")
    os.makedirs(os.path.dirname(state_db), exist_ok=True)

    store = StateStore(state_db, monitor_dir=monitor_dir)
    adapter = IBAdapter()
    ib_cfg = live_cfg.get("ib", {})

    try:
        await adapter.async_connect(
            host=ib_cfg.get("host", "127.0.0.1"),
            port=int(ib_cfg.get("port", 7497)),
            client_id=int(ib_cfg.get("client_id", 1)),
        )
    except Exception as exc:
        log.error("IB connection failed: %s", exc)
        store.close()
        return
    log.info("IB connected: %s:%s", ib_cfg.get("host"), ib_cfg.get("port"))

    # Start watchdog
    try:
        await adapter.start_watchdog(on_fatal=lambda: asyncio.get_running_loop().call_soon(
            lambda: log.critical("IB watchdog triggered shutdown; raising SystemExit"))
        )
    except Exception:
        log.exception("IBAdapter.start_watchdog failed — continuing without watchdog.")

    orch = FutureLiveOrchestrator(
        lags_cfg=lags_cfg,
        params=params,
        live_cfg=live_cfg,
        store=store,
        adapter=adapter,
        monitor_dir=monitor_dir,
    )

    try:
        await orch.build()
        await orch.run()
    except KeyboardInterrupt:
        log.info("KeyboardInterrupt — stopping.")
    except Exception as exc:
        log.exception("Unexpected error during live futures execution — stopping: %s", exc)
    finally:
        await orch.shutdown(flatten_on_exit=flatten_on_exit)


def run_future(
    lags_cfg: dict, params: dict, live_cfg: dict, flatten_on_exit: bool = False,
) -> None:
    asyncio.run(_run_future_async(lags_cfg, params, live_cfg, flatten_on_exit))
