import asyncio
import logging
from datetime import datetime
from typing import Any

from src.engine.execution.order import OrderExecutor, TASK_ROLLOVER

log = logging.getLogger("live.future.roll")


def make_roll_handlers(managers, strategies, adapter, sym_exchange, alias_to_base, store):
    """Return check_roll_and_dispatch.

    Front/back bar buffering removed — runner now calls _check_roll_and_dispatch
    directly with both bars after fetching back-contract data.
    """

    def _schedule_roll_twap(strat, leg: str, old_contract, new_contract) -> None:
        """Schedule a TWAP rollover for one leg of a strategy.

        Uses ``OrderExecutor.build_roll_place_fn`` to build a typed place_fn
        for the calendar-spread (BAG) combo order, then enqueues it via the
        strategy's TWAP executor.  If the strategy has no open position in this
        leg the call is a no-op.
        """
        old_sym = getattr(old_contract, "symbol", "?")
        old_exp = getattr(old_contract, "lastTradeDateOrContractMonth", "?")
        new_exp = getattr(new_contract, "lastTradeDateOrContractMonth", "?")

        qty = abs(strat._net_qty_a) if leg == "A" else abs(strat._net_qty_b)
        if qty < 1e-10:
            log.info(
                "[%s] Roll: zero qty for leg %s (%s→%s) — no order.",
                strat._sid, leg, old_exp, new_exp,
            )
            return

        direction  = strat._spread_dir
        if leg == "A":
            close_side = "SELL" if direction > 0 else "BUY"
        else:
            close_side = "BUY"  if direction > 0 else "SELL"

        exchange = strat._exchange_a if leg == "A" else strat._exchange_b
        order_exec = OrderExecutor(adapter)

        sig_id = strat._store.upsert_signal(
            strategy_id = strat._sid,
            direction   = direction,
            z           = 0.0,
            qty_a       = qty if leg == "A" else 0.0,
            qty_b       = qty if leg == "B" else 0.0,
            status      = "scheduled",
            reason      = "rollover",
        )

        place_fn = order_exec.build_roll_place_fn(
            old_contract = old_contract,
            new_contract = new_contract,
            close_side   = close_side,
            symbol       = old_sym,
            exchange     = exchange,
        )

        strat._executor.schedule(
            signal_id    = sig_id,
            leg          = leg,
            asset        = old_sym,
            side         = close_side,
            total_qty    = qty,
            n_slices     = 1,          # roll is a single atomic BAG order
            interval_sec = getattr(strat.config, "twap_interval_sec", 60),
            place_fn     = place_fn,
            mode         = "exit",
            task_type    = TASK_ROLLOVER,
        )

        log.info(
            "[%s] Roll TWAP scheduled: leg=%s  %s→%s  side=%s  qty=%.0f",
            strat._sid, leg, old_exp, new_exp, close_side, qty,
        )

    def _check_roll_and_dispatch(sym: str, front_bar: dict, back_bar: dict) -> None:
        mgr = managers[sym]
        old_front = mgr.current_front
        old_back  = mgr.current_back
        try:
            date_obj = datetime.strptime(front_bar["date"], "%Y-%m-%d")
            rolled = mgr.on_new_bar(
                date        = date_obj,
                front_close = float(front_bar["close"]),
                front_vol   = float(front_bar.get("volume", 0)),
                back_close  = float(back_bar["close"]),
                back_vol    = float(back_bar.get("volume", 0)),
            )
        except Exception:
            log.exception("[%s] Roll check error", sym)
            rolled = False

        if rolled and old_back is not None:
            new_front = mgr.current_front
            adapter.clear_contract_cache(sym, sym_exchange[sym])

            # Persist the new front-month so a restart can detect any further
            # roll that occurs while the system is stopped.
            store.save_contract_state(
                symbol       = sym,
                local_symbol = getattr(new_front, "localSymbol", "") if new_front else "",
                expiry       = getattr(new_front, "lastTradeDateOrContractMonth", "") if new_front else "",
            )

            for strat in strategies:
                cfg   = strat.config
                sym_a = cfg.instrument_id_a.split(".")[0]
                sym_b = cfg.instrument_id_b.split(".")[0]
                if sym == sym_a:
                    _schedule_roll_twap(strat, "A", old_front, new_front)
                elif sym == sym_b:
                    _schedule_roll_twap(strat, "B", old_front, new_front)

            new_back = mgr.current_back
            for alias, base in alias_to_base.items():
                if base == sym and new_back is not None:
                    for strat in strategies:
                        sym_b2 = strat.config.instrument_id_b.split(".")[0]
                        if alias == sym_b2:
                            _schedule_roll_twap(strat, "B", old_back, new_back)

        # Dispatch adjusted bars to all relevant strategies.
        adj_bar = mgr.adjust_bar(front_bar)
        for strat in strategies:
            sym_a = strat.config.instrument_id_a.split(".")[0]
            sym_b = strat.config.instrument_id_b.split(".")[0]
            if sym in (sym_a, sym_b):
                strat.on_external_bar(sym, adj_bar)

        adj_back_bar = mgr.adjust_bar(back_bar)
        for alias, base in alias_to_base.items():
            if base == sym:
                for strat in strategies:
                    sym_a = strat.config.instrument_id_a.split(".")[0]
                    sym_b = strat.config.instrument_id_b.split(".")[0]
                    if alias in (sym_a, sym_b):
                        strat.on_external_bar(alias, adj_back_bar)

    return _check_roll_and_dispatch
