import asyncio
import logging
import pathlib
from typing import Any, Tuple

log = logging.getLogger("live.future.manager")


async def build_managers_and_series(
    adapter,
    sym_exchange: dict,
    tmp_dir: str,
    live_cfg: dict,
    store=None,
    alias_to_base: dict | None = None,
) -> Tuple[dict, dict]:
    """Build LiveContractManager instances and continuous series for each symbol.

    Returns (managers, series_map).

    Parameters
    ----------
    store         : Optional StateStore used for roll-history persistence.
    alias_to_base : Mapping ``{"GC2": "GC", ...}``.  Used to derive
                    ``leg_id = "{base}_{alias}"`` for each symbol.
    """
    from src.brokers.ib.contracts.manager import LiveContractManager

    years_history = int(live_cfg.get("history_years", 2))
    history_request_delay = float(live_cfg.get("history_request_delay", 2.0))

    # Build reverse map alias → base  →  base → alias  so we can look up
    # an alias for each base symbol.
    base_to_alias: dict[str, str] = {}
    if alias_to_base:
        base_to_alias = {v: k for k, v in alias_to_base.items()}

    managers: dict[str, LiveContractManager] = {}
    series_map: dict[str, Any] = {}

    sym_list = list(sym_exchange.items())
    log.info(
        "Downloading continuous series for %d symbols from IB (history_request_delay=%.1fs between requests).",
        len(sym_list), history_request_delay,
    )

    for idx, (sym, exchange) in enumerate(sym_list):
        sym_tmp = pathlib.Path(tmp_dir) / sym
        sym_tmp.mkdir(parents=True, exist_ok=True)

        leg_id = f"{sym}_{base_to_alias[sym]}" if sym in base_to_alias else sym

        mgr = LiveContractManager(
            ib=adapter._ib,
            symbol=sym,
            exchange=exchange,
            roll_days=int(live_cfg.get("roll_days", 5)),
            duration_str=live_cfg.get("duration_str", "6 M"),
            store=store,
            leg_id=leg_id,
        )
        try:
            front_df, back_df = await mgr.build_initial_series_async(years=years_history, tmp_dir=sym_tmp)
        except Exception as exc:
            log.error("[%s] Failed to build continuous series: %s", sym, exc)
            adapter.disconnect()
            raise
        managers[sym] = mgr
        series_map[sym] = front_df
        # Back series handling (the caller may have alias mapping)
        series_map[f"{sym}_back_series"] = back_df
        log.info("[%s] Series ready: %d bars  (%d/%d)", sym, len(front_df), idx + 1, len(sym_list))
        if idx < len(sym_list) - 1:
            await asyncio.sleep(history_request_delay)

    return managers, series_map
