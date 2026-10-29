"""WFALiveCryptoStrategy — live crypto strategy via NautilusTrader Hyperliquid adapter.

Uses NautilusTrader's built-in Hyperliquid execution and data clients.
Orders are dispatched through NautilusTrader's standard submit_order pipeline
so the strategy remains exchange-agnostic at the signal level.

Execution flow (same-bar — no T0/T1 delay)
-------------------------------------------
1. Bar closes          →  on_bar() runs IS/OOS logic, z-score computed.
2. Signal fires        →  _do_enter_tranche() schedules TWAP immediately.
3. executor.tick()     →  fires child market-order slices every interval_sec
                          via _NautilusAdapterShim → strategy.submit_order().

Startup
-------
Call ``pre_start()`` BEFORE ``node.run()`` to:
  1. Run ``_reconcile()`` (restore β/μ/σ and positions from StateStore).
  2. Mark ``_reconciled = True`` so ``on_start()`` skips a second reconcile.

If β/μ/σ are already in the DB (from a previous run) the strategy will begin
producing signals immediately.  Otherwise it accumulates ``in_sample`` live
bars before estimating.

If external DataFrames are available (e.g. fetched from an API) they can be
passed to ``warmup_from_dataframe()`` after ``pre_start()`` to seed the price
buffers without touching any CSV files.

TWAP sizing
-----------
  total_notional    = qty × price
  n_slices          = min(ceil(total_notional / twap_notional_per_slice), twap_n_slices)
  slice_qty         = remaining_qty / slices_left  (rolling, never drifts)

Restart safety
--------------
  _reconcile()      restores β/μ/σ and open positions from StateStore.
  executor.resume_from_store() + _resume_twap_for_signal() wires up
  the NautilusTrader shim for any running TWAPs.
"""
from __future__ import annotations

import datetime as _dt
import logging
import weakref
from typing import Optional

import pandas as pd

from nautilus_trader.model.data import Bar, BarSpecification, BarType
from nautilus_trader.model.enums import AggregationSource, BarAggregation, OrderSide, PriceType, TimeInForce
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.objects import Quantity

from src.strategies.live.base.strategy import WFALiveStrategyBase
from src.strategies.base.strategy import WFAStrategyConfig
from src.storage.state_store import StateStore
from src.engine.execution.twap import TwapExecutor
from src.engine.data.loader import SIZE_PREC

log = logging.getLogger(__name__)


# ── NautilusTrader adapter shim ───────────────────────────────────────────────

class _NautilusAdapterShim:
    """Bridges TwapExecutor's place_fn protocol to NautilusTrader submit_order.

    The strategy is held weakly to avoid reference cycles.
    One shim is created per TWAP leg so multiple strategies never share state.

    mode='exit' (default): the ``qty`` argument is the number of contracts.
    mode='entry': the ``qty`` argument is a USD notional target; the shim
    fetches the current mid-price from the NautilusTrader quote cache and
    converts notional → contracts at that instant.
    """

    def __init__(
        self,
        strategy: "WFALiveCryptoStrategy",
        mode: str = "exit",
        fallback_price: float = 0.0,
    ) -> None:
        self._strategy_ref  = weakref.ref(strategy)
        self._mode          = mode
        self._fallback_price = fallback_price

    def place_market_order(self, asset: str, side: str, qty_or_notional: float) -> str:
        strategy = self._strategy_ref()
        if strategy is None:
            log.error("_NautilusAdapterShim: strategy was garbage-collected.")
            return ""

        venue_part = strategy.config.instrument_id_a.split(".")[-1]
        ref_id = strategy.config.instrument_id_a.split(".")[0]
        ref_sym = ref_id.split("-")[0]
        suffix = ref_id[len(ref_sym):]
        iid = InstrumentId.from_str(f"{asset}{suffix}.{venue_part}")

        # ── resolve qty from notional for entry mode ──────────────────────
        if self._mode == "entry":
            notional = qty_or_notional
            quote = strategy.cache.quote_tick(iid)
            if quote is not None:
                ask = float(quote.ask_price)
                bid = float(quote.bid_price)
                mid = (ask + bid) / 2.0 if ask > 0 and bid > 0 else max(ask, bid)
            else:
                mid = 0.0
            price = mid if mid > 0.0 else self._fallback_price
            if price <= 0.0:
                log.error(
                    "_NautilusAdapterShim entry: no valid price for %s (mid=%.4f fallback=%.4f) — order skipped.",
                    asset, mid, self._fallback_price,
                )
                return ""
            qty = notional / price
            log.debug(
                "Entry shim: notional=%.2f price=%.4f -> raw_qty=%.8f %s",
                notional, price, qty, asset,
            )
        else:
            qty = qty_or_notional

        # ── reject zero / negative / NaN quantities ──────────────────────
        # Compute the exact string that will be passed to Quantity.from_str
        # so we can detect quantities that would round to zero with the
        # configured precision (e.g. 0.00000001 with SIZE_PREC=8).
        if strategy.config.integer_qty:
            qty_formatted = f"{qty:.0f}"
            qty_final = float(qty_formatted)
        else:
            qty_formatted = f"{qty:.{SIZE_PREC}f}"
            qty_final = float(qty_formatted)

        if qty_final <= 0.0 or (isinstance(qty, float) and qty != qty):
            log.warning(
                "_NautilusAdapterShim: skipping %s order for %s — "
                "raw_qty=%.8f formatted_qty=%s mode=%s reason=%s",
                side, asset, qty, qty_formatted, self._mode,
                "nan" if isinstance(qty, float) and qty != qty else "<=0 after precision rounding",
            )
            return ""

        order = strategy.order_factory.market(
            instrument_id = iid,
            order_side    = OrderSide.BUY if side == "BUY" else OrderSide.SELL,
            quantity      = Quantity.from_str(qty_formatted),
            time_in_force = TimeInForce.IOC,
        )
        strategy.submit_order(order)
        return str(order.client_order_id)


# ── strategy ──────────────────────────────────────────────────────────────────

class WFALiveCryptoStrategy(WFALiveStrategyBase):
    """Live crypto strategy using NautilusTrader Hyperliquid adapter."""

    def __init__(
        self,
        config:      WFAStrategyConfig,
        store:       StateStore,
        executor:    TwapExecutor,
        strategy_id: str,
        hyperliquid_config: Optional[dict] = None,
    ) -> None:
        super().__init__(config, store, executor, strategy_id)
        # Set True by pre_start() so on_start() skips a second reconcile.
        self._reconciled: bool = False
        # Tracks which instruments have loaded (initialised here so on_stop/
        # restart cannot hit AttributeError before on_start fires).
        self._instruments_ready: set = set()
        # Last date processed via warmup/replay — mirrors future strategy field.
        self._last_processed_date = None

        # ── 5-min bar types (subscribed instead of daily for live) ────────
        _5min_spec = BarSpecification(5, BarAggregation.MINUTE, PriceType.LAST)
        self._bar_type_5min_a: BarType = BarType(
            self._iid_a, _5min_spec, AggregationSource.EXTERNAL
        )
        self._bar_type_5min_b: BarType = BarType(
            self._iid_b, _5min_spec, AggregationSource.EXTERNAL
        )

        # ── EOD fetch config (set by configure_eod_fetch before node.run) ──
        self._eod_testnet:   bool = False
        self._eod_in_sample: int  = 500

        # ── last day for which EOD signal was generated (persists via DB) ──
        self._last_signal_day: Optional[_dt.date] = None
        
        # Store Hyperliquid configuration for NAV calculation
        self._hyperliquid_config = hyperliquid_config or {}

    # ── EOD fetch configuration ───────────────────────────────────────────

    def configure_eod_fetch(self, testnet: bool, in_sample: int) -> None:
        """Wire EOD fetch parameters.  Call after construction, before pre_start()."""
        self._eod_testnet   = testnet
        self._eod_in_sample = in_sample

    # ── lifecycle ─────────────────────────────────────────────────────────

    def pre_start(self) -> None:
        """Reconcile DB state before ``node.run()``.

        Call this for each strategy immediately after construction and
        **before** starting the NautilusTrader node.  Restores β/μ/σ and
        any open positions from StateStore, then marks ``_reconciled`` so
        ``on_start()`` does not repeat the reconcile.

        If externally-fetched price data is available, call
        ``warmup_from_dataframe(df_a, df_b)`` afterwards to seed the price
        buffers.  Do **not** read CSV files here.
        """
        self._reconcile()
        self._reconciled = True        # Restore last_signal_day from DB so on_bar skips re-processing today
        # if we already handled EOD before this restart.
        last_date_str = self._store.get_last_bar_date(self._sid)
        if last_date_str:
            try:
                self._last_signal_day = _dt.date.fromisoformat(last_date_str)
                log.info(
                    "[%s] pre_start: last_signal_day restored from DB: %s",
                    self._sid, self._last_signal_day,
                )
            except ValueError:
                log.warning(
                    "[%s] pre_start: invalid last_bar_date in DB (%r) — ignoring.",
                    self._sid, last_date_str,
                )
        log.info("[%s] pre_start complete.", self._sid)

    def on_start(self) -> None:
        # DataEngine checks self.cache.instrument(iid) before allowing
        # subscribe_quote_ticks.  The cache is populated when DataEngine
        # processes an instrument object — which happens via request_instrument():
        #   1. request_instrument(iid) → DataClient._request_instrument()
        #      → looks up from InstrumentProvider (has all 523 instruments)
        #      → _handle_data(instrument) → DataEngine → cache.add_instrument()
        #      → on_instrument() fires
        #   2. on_instrument() → subscribe_quote_ticks() → cache already has it → OK
        self._instruments_ready = set()
        if not self._reconciled:
            self._reconcile()

        for iid in (self._iid_a, self._iid_b):
            if self.cache.instrument(iid) is not None:
                # Instrument already in cache (e.g. second strategy using same
                # instrument, or warm restart).  Subscribe directly.
                self.subscribe_quote_ticks(iid)
                self._instruments_ready.add(iid)
                log.info("[%s] on_start: instrument cached — subscribed quote ticks: %s", self._sid, iid)
            else:
                # Request the instrument from DataClient's InstrumentProvider.
                # DataEngine will add it to cache then fire on_instrument().
                self.request_instrument(iid)
                log.info("[%s] on_start: requesting instrument (will subscribe on on_instrument): %s", self._sid, iid)

    def on_instrument(self, instrument) -> None:  # type: ignore[override]
        """Subscribe quote ticks once DataEngine confirms instrument is in cache."""
        if instrument.id not in (self._iid_a, self._iid_b):
            return
        if instrument.id in self._instruments_ready:
            return  # already subscribed (fast-path in on_start)
        self._instruments_ready.add(instrument.id)
        self.subscribe_quote_ticks(instrument.id)
        log.info("[%s] on_instrument: instrument in cache — subscribed quote ticks: %s", self._sid, instrument.id)

    def on_quote_tick(self, tick) -> None:  # type: ignore[override]
        """Always update mid-price cache; delegate stop-loss check to parent."""
        mid = (float(tick.bid_price) + float(tick.ask_price)) / 2.0
        if mid <= 0.0:
            return
        if tick.instrument_id == self._iid_a:
            self._last_mid_a = mid
        elif tick.instrument_id == self._iid_b:
            self._last_mid_b = mid
        else:
            return
        # Delegate stop-loss logic to base (only acts when in position + params set).
        super().on_quote_tick(tick)

    # ── 5-min tick (called from crypto.py tick thread) ─────────────────────

    def on_5min_tick(self, now: _dt.datetime) -> None:
        """Drive TWAP, stoploss, EOD signal and NAV monitoring every 5 minutes.

        Called from the background tick thread in ``crypto.py`` every 5 minutes.
        Uses ``_last_mid_a`` / ``_last_mid_b`` maintained by ``on_quote_tick``
        so no bar subscription is needed.

        Flow
        ----
        1. Log tick time, current mid-prices, TWAP / position state.
        2. Fire exactly ONE TWAP child-order slice (executor.tick_one).
        3. Check z-score stoploss with latest mid-prices.
        4. New-day check — fetch EOD closes and run _process_wfa_bar once per day.
        5. Log NAV.
        """
        price_a = self._last_mid_a
        price_b = self._last_mid_b
        bar_date = now.date()

        # Fallback: try the NautilusTrader quote cache if on_quote_tick hasn't
        # fired yet (first few seconds after startup).
        if price_a is None:
            q = self.cache.quote_tick(self._iid_a)
            if q is not None:
                ask, bid = float(q.ask_price), float(q.bid_price)
                price_a = self._last_mid_a = (ask + bid) / 2.0 if ask > 0 and bid > 0 else max(ask, bid)
        if price_b is None:
            q = self.cache.quote_tick(self._iid_b)
            if q is not None:
                ask, bid = float(q.ask_price), float(q.bid_price)
                price_b = self._last_mid_b = (ask + bid) / 2.0 if ask > 0 and bid > 0 else max(ask, bid)

        if price_a is None or price_b is None or price_a <= 0.0 or price_b <= 0.0:
            # Safety-net: if subscribe_quote_ticks wasn't processed yet, retry now
            # that the instrument is likely in cache (node has been running).
            for iid in (self._iid_a, self._iid_b):
                if self.cache.instrument(iid) is not None and iid not in self._instruments_ready:
                    try:
                        self.subscribe_quote_ticks(iid)
                        self._instruments_ready.add(iid)
                        log.info(
                            "[%s] on_5min_tick: late subscribe_quote_ticks: %s",
                            self._sid, iid,
                        )
                    except Exception as _exc:
                        log.warning(
                            "[%s] on_5min_tick: late subscribe_quote_ticks failed: %s",
                            self._sid, _exc,
                        )
            log.info(
                "[%s] 5-min tick %s | no mid-price yet (A=%s B=%s) — skipping.",
                self._sid, now.strftime("%Y-%m-%d %H:%M"),
                price_a, price_b,
            )
            return

        active_twap_count = sum(
            1 for e in self._executor._active.values() if e.slices_left > 0
        )
        log.info(
            "[%s] 5-min tick %s | A=%.4f  B=%.4f | in_pos=%s  tranches=%d "
            "active_twap=%d  cooling=%s",
            self._sid, now.strftime("%Y-%m-%d %H:%M"),
            price_a, price_b,
            bool(self._tranches), len(self._tranches),
            active_twap_count,
            self._cooling_off,
        )

        # ─ 1. TWAP: lazy place_fn wiring then fire one child-order slice ─
        # Wire any resumed TWAP entries whose place_fn was not set at startup
        # (crypto defers wiring until the node is live and quote-ticks flow).
        for key, entry in list(self._executor._active.items()):
            if entry.place_fn is None:
                # Find which of our executing signals owns this TWAP entry.
                owned_ids = {
                    sig["id"] for sig in self._store.get_pending_signals(self._sid)
                    if sig["status"] == "executing"
                }
                if key[0] in owned_ids:
                    shim = _NautilusAdapterShim(self, mode=entry.mode)
                    entry.place_fn = shim.place_market_order
                    log.info(
                        "[%s] Lazy TWAP place_fn wired on first tick: "
                        "signal=%d leg=%s mode=%s",
                        self._sid, key[0], entry.leg, entry.mode,
                    )

        if active_twap_count > 0:
            fired = self._executor.tick_one()
            if fired:
                remaining = sum(
                    e.slices_left for e in self._executor._active.values()
                )
                log.info(
                    "[%s] TWAP slice fired.  slices_remaining_total=%d",
                    self._sid, remaining,
                )
            else:
                log.info(
                    "[%s] TWAP active but no slice fired this tick "
                    "(place_fn not wired yet or all done).",
                    self._sid,
                )

        # ─ 2. Stoploss check with current mid-prices ────────────────────
        if self._tranches and self._is_beta is not None:
            stopped = self._check_stop_loss_z(price_a, price_b, date_val=bar_date)
            if stopped:
                log.info(
                    "[%s] Stoploss triggered on 5-min tick at %s.",
                    self._sid, now.strftime("%Y-%m-%d %H:%M"),
                )

        # ─ 3. New-day EOD signal generation ──────────────────────────
        if self._last_signal_day is None or bar_date > self._last_signal_day:
            log.info(
                "[%s] New day detected (%s > %s) — fetching EOD closes.",
                self._sid,
                bar_date,
                self._last_signal_day if self._last_signal_day else "none",
            )
            self._run_eod_signal(bar_date)
        else:
            log.debug(
                "[%s] Same day (%s) — EOD signal already processed; skipping.",
                self._sid, bar_date,
            )

        # ─ 4. NAV log ───────────────────────────────────────────────
        try:
            nav = self._get_nav()
            log.info(
                "[%s] NAV=%.2f  in_position=%s  tranches=%d",
                self._sid, nav, bool(self._tranches), len(self._tranches),
            )
        except Exception:
            log.exception("[%s] NAV fetch failed.", self._sid)

    def _run_eod_signal(self, bar_date: _dt.date) -> None:
        """Fetch EOD closes, run WFA bar logic, and persist the processed day.

        Called at most once per calendar day from ``on_bar``.  After this
        returns (success or failure), ``_last_signal_day`` is set to
        ``bar_date`` so subsequent 5-min bars on the same day are skipped.
        """
        from src.hyperliquid.history import fetch_daily_closes

        sym_a = self.config.instrument_id_a.split("-")[0]
        sym_b = self.config.instrument_id_b.split("-")[0]

        try:
            df_a = fetch_daily_closes(
                sym_a, n_bars=self._eod_in_sample, testnet=self._eod_testnet
            )
            df_b = fetch_daily_closes(
                sym_b, n_bars=self._eod_in_sample, testnet=self._eod_testnet
            )
        except Exception:
            log.exception(
                "[%s] _run_eod_signal: EOD fetch failed — skipping signal for %s.",
                self._sid, bar_date,
            )
            self._last_signal_day = bar_date
            return

        if df_a.empty or df_b.empty:
            log.warning(
                "[%s] _run_eod_signal: empty EOD data for %s/%s on %s — skipping.",
                self._sid, sym_a, sym_b, bar_date,
            )
            self._last_signal_day = bar_date
            return

        # Align on common dates (fetch_daily_closes already strips today's
        # incomplete bar, so the last row IS the settled EOD close).
        common = df_a.index.intersection(df_b.index)
        if len(common) == 0:
            log.warning(
                "[%s] _run_eod_signal: no common dates between %s and %s on %s.",
                self._sid, sym_a, sym_b, bar_date,
            )
            self._last_signal_day = bar_date
            return

        eod_ts   = common[-1]
        eod_date = eod_ts.date()
        eod_a    = float(df_a.loc[eod_ts, "Close"])
        eod_b    = float(df_b.loc[eod_ts, "Close"])

        # Guard: don't re-process a date we already handled in warmup/replay.
        if (
            self._last_processed_date is not None
            and eod_date <= self._last_processed_date
        ):
            log.info(
                "[%s] _run_eod_signal: EOD date %s already processed "
                "(last_processed=%s) — skipping _process_wfa_bar.",
                self._sid, eod_date, self._last_processed_date,
            )
            # Still mark today handled so we don't loop on next bar.
            self._last_signal_day = bar_date
            self._store.set_last_bar_date(self._sid, str(eod_date))
            return

        log.info(
            "[%s] _run_eod_signal: processing EOD bar %s  A=%.4f  B=%.4f",
            self._sid, eod_date, eod_a, eod_b,
        )
        self._process_wfa_bar(eod_a, eod_b, eod_date)
        self._last_processed_date = eod_date
        self._last_signal_day     = bar_date
        # Persist date + z-score when available
        z_to_store: float | None = None
        if self.rec_zscores:
            z = self.rec_zscores[-1]
            if isinstance(z, (int, float)) and not (isinstance(z, float) and z != z):
                z_to_store = z
        self._store.set_last_bar_date(self._sid, str(eod_date), z_to_store)
        log.info(
            "[%s] _run_eod_signal complete: eod_date=%s  z=%s  in_pos=%s",
            self._sid, eod_date,
            f"{self.rec_zscores[-1]:.3f}" if self.rec_zscores else "n/a",
            bool(self._tranches),
        )

    def on_stop(self) -> None:
        # Cancel all TWAP slices owned by this strategy.
        owned = {sig["id"] for sig in self._store.get_pending_signals(self._sid)}
        for key in list(self._executor._active.keys()):
            if key[0] in owned:
                self._executor.cancel(*key)
        super().on_stop()

    # ── execution hooks ───────────────────────────────────────────────────

    def _do_enter_tranche(
        self,
        direction: int,
        qty_a:     float,
        qty_b:     float,
        date_val,
        z:         float,
        price_a:   float,
        price_b:   float,
    ) -> None:
        """Submit TWAP market orders for both legs, same-bar.

        Entry uses fixed-notional slicing: each TWAP tick determines the live
        price and buys ``notional_per_slice / live_price`` contracts, so the
        total deployed notional stays stable regardless of intra-TWAP moves.
        """
        # _current_entry_sig_id was set by WFALiveStrategyBase._enter_tranche.
        sig_id = self._current_entry_sig_id
        if sig_id is None:
            log.error("[%s] _do_enter_tranche called with no current_entry_sig_id", self._sid)
            return

        self._store.update_signal_status(sig_id, "executing")

        side_a = OrderSide.BUY  if direction > 0 else OrderSide.SELL
        side_b = OrderSide.SELL if direction > 0 else OrderSide.BUY

        n_a, _ = self._twap_slices(qty_a, price_a)
        n_b, _ = self._twap_slices(qty_b, price_b)

        notional_a = qty_a * price_a
        notional_b = qty_b * price_b

        self._schedule_twap_leg(
            sig_id, "A", self._iid_a, side_a, notional_a, n_a,
            mode="entry", fallback_price=price_a,
        )
        self._schedule_twap_leg(
            sig_id, "B", self._iid_b, side_b, notional_b, n_b,
            mode="entry", fallback_price=price_b,
        )

    def _do_exit_all(
        self,
        price_a: float,
        price_b: float,
        date_val,
        z:       float,
        reason:  str,
    ) -> None:
        """Submit TWAP market orders to close both legs."""
        # _current_exit_sig_id was set by WFALiveStrategyBase._exit_all.
        sig_id = self._current_exit_sig_id
        if sig_id is None:
            log.error("[%s] _do_exit_all called with no current_exit_sig_id", self._sid)
            return

        scheduled = 0
        if abs(self._net_qty_a) > 1e-10:
            side_a = OrderSide.SELL if self._net_qty_a > 0.0 else OrderSide.BUY
            n_a, _ = self._twap_slices(abs(self._net_qty_a), price_a)
            self._schedule_twap_leg(sig_id, "A", self._iid_a, side_a,
                                    abs(self._net_qty_a), n_a)
            scheduled += 1

        if abs(self._net_qty_b) > 1e-10:
            side_b = OrderSide.SELL if self._net_qty_b > 0.0 else OrderSide.BUY
            n_b, _ = self._twap_slices(abs(self._net_qty_b), price_b)
            self._schedule_twap_leg(sig_id, "B", self._iid_b, side_b,
                                    abs(self._net_qty_b), n_b)
            scheduled += 1

        if scheduled == 0:
            # Position already flat — nothing to close; mark signal done immediately.
            log.warning(
                "[%s] _do_exit_all: both legs are flat (net_a=%.6f net_b=%.6f) "
                "— no orders placed.  sig=%d reason=%s",
                self._sid, self._net_qty_a, self._net_qty_b, sig_id, reason,
            )
            self._store.update_signal_status(sig_id, "done", "already_flat")

    def _get_nav(self) -> float:
        """Get account equity from Hyperliquid API.
        
        Uses Hyperliquid SDK to fetch spot USDC balance (equity in hyperliquid account).
        Falls back to config.initial_cash if API call fails.
        """
        try:
            # Import Hyperliquid SDK
            try:
                from hyperliquid.info import Info
                from hyperliquid.utils import constants
            except ImportError:
                log.error("[%s] hyperliquid-python-sdk not installed. Install with: pip install hyperliquid-python-sdk", self._sid)
                return self.config.initial_cash
            
            # Get wallet address from hyperliquid config
            wallet_address = self._hyperliquid_config.get("wallet_address")
            if not wallet_address:
                log.warning("[%s] No wallet_address in hyperliquid config", self._sid)
                return self.config.initial_cash
            
            testnet = self._hyperliquid_config.get("testnet", False)
            
            try:
                # Initialize Hyperliquid Info API
                is_mainnet = not testnet
                base_url = constants.MAINNET_API_URL if is_mainnet else constants.TESTNET_API_URL
                info = Info(base_url=base_url, skip_ws=True)
                
                # Fetch spot USDC balance
                spot_state = info.spot_user_state(wallet_address)
                spot_usdc = 0.0
                for b in spot_state.get('balances', []):
                    if b.get('coin') == 'USDC':
                        spot_usdc = float(b.get('total', 0) or 0)
                        log.debug("[%s] Spot USDC balance: $%.2f", self._sid, spot_usdc)
                        return spot_usdc
                
                # If no USDC found in spot balances, return initial cash
                log.warning("[%s] No USDC balance found in spot balances", self._sid)
                return self.config.initial_cash
                
            except Exception as e:
                log.warning("[%s] Hyperliquid API call failed: %s", self._sid, e)
                return self.config.initial_cash
                
        except Exception:
            log.exception("[%s] _get_nav failed", self._sid)
            return self.config.initial_cash

    # ── TWAP wiring ───────────────────────────────────────────────────────

    def _schedule_twap_leg(
        self,
        sig_id:         int,
        leg:            str,
        iid:            InstrumentId,
        side:           OrderSide,
        qty_or_notional: float,
        n_slices:       int,
        mode:           str = "exit",
        fallback_price: float = 0.0,
    ) -> None:
        """Register one TWAP leg; each leg gets its own shim instance.

        For exit mode, ``qty_or_notional`` is the number of contracts to close.
        For entry mode, ``qty_or_notional`` is the USD notional to deploy; the
        shim converts to contracts using the live price at each tick.
        """
        side_str = "BUY" if side == OrderSide.BUY else "SELL"
        symbol   = iid.symbol.value
        shim     = _NautilusAdapterShim(self, mode=mode, fallback_price=fallback_price)

        self._executor.schedule(
            signal_id    = sig_id,
            leg          = leg,
            asset        = symbol,
            side         = side_str,
            total_qty    = qty_or_notional,
            n_slices     = n_slices,
            interval_sec = self.config.twap_interval_sec,
            place_fn     = shim.place_market_order,
            mode         = mode,
        )
        log.info(
            "[%s] TWAP leg scheduled: sig=%d leg=%s %s %.4f %s slices=%d mode=%s",
            self._sid, sig_id, leg, side_str, qty_or_notional, symbol, n_slices, mode,
        )

    def _resume_twap_for_signal(self, sig: dict) -> None:
        """Wire NautilusTrader shim to resumed TWAP entries after restart."""
        sig_id = sig["id"]
        for key, entry in self._executor._active.items():
            if key[0] == sig_id and entry.place_fn is None:
                shim = _NautilusAdapterShim(self, mode=entry.mode)
                entry.place_fn = shim.place_market_order
                log.info(
                    "[%s] Resumed TWAP place_fn wired: signal=%d leg=%s mode=%s",
                    self._sid, sig_id, entry.leg, entry.mode,
                )

    # ── warmup from historical data ───────────────────────────────────────

    def warmup_from_dataframe(
        self,
        df_a: pd.DataFrame,
        df_b: pd.DataFrame,
    ) -> None:
        """Seed price buffers from historical DataFrames and estimate β/μ/σ if needed.

        Takes the last ``in_sample`` bars (aligned on common dates), seeds
        ``_prices_a`` / ``_prices_b``, and sets ``_current_n`` so the strategy
        is ready to produce signals on the very first live bar.

        Estimation (Johansen) is skipped when either guard fires:

        * **Position guard** — ``_tranches`` is non-empty after ``_reconcile()``.
          β/μ/σ must remain consistent while a trade is open.
        * **Freshness guard** — β already in DB; re-estimation deferred to the
          next OOS boundary (handled naturally by ``_process_wfa_bar``).

        Must be called after ``_reconcile()`` (either via ``pre_start()`` or
        after a manual reconcile).
        """
        def _normalize(df: pd.DataFrame) -> pd.DataFrame:
            if "date" in df.columns:
                df = df.set_index("date")
            df.index = pd.to_datetime(df.index).normalize()
            df = df.sort_index()
            if "Close" not in df.columns and "close" in df.columns:
                df = df.rename(columns={"close": "Close"})
            elif "Close" not in df.columns:
                df.columns = [c.capitalize() for c in df.columns]
            return df[["Close"]].dropna()

        da = _normalize(df_a.copy())
        db = _normalize(df_b.copy())

        # Retain normalized DataFrames for _prev_z seeding and chart backfill
        self._seed_df_a = da
        self._seed_df_b = db

        common = da.index.intersection(db.index)
        # Exclude today's bar — it may be incomplete (intraday price, not EOD close).
        # Match tz-awareness of the index so the comparison never raises.
        today_utc = pd.Timestamp.utcnow().normalize()
        if common.tz is None:
            today_utc = today_utc.tz_localize(None)
        common = common[common < today_utc]
        if len(common) < self.config.in_sample:
            log.warning(
                "[%s] warmup_from_dataframe: only %d common bars (need %d) "
                "— skipping warmup.",
                self._sid, len(common), self.config.in_sample,
            )
            return

        common = common[-self.config.in_sample:]
        self._prices_a = list(da.loc[common, "Close"].astype(float))
        self._prices_b = list(db.loc[common, "Close"].astype(float))
        
        reconciled_n = self._current_n  # restored by _reconcile(); 0 on first run

        # Guard 1: open position — β/μ/σ must stay frozen.
        if self._tranches and self._is_beta is not None:
            self._current_n = max(reconciled_n, self.config.in_sample)
            log.info(
                "[%s] Warmup: kept DB params (open position) "
                "β=%.4f μ=%.4f σ=%.6f bars=%d",
                self._sid, self._is_beta, self._is_mu, self._is_sigma,
                self._current_n,
            )

        # Guard 2: fresh DB params — skip until next scheduled OOS boundary.
        elif self._is_beta is not None:
            self._current_n      = max(reconciled_n, self.config.in_sample)
            oos_bar_idx          = self._current_n - self.config.in_sample
            bars_into_window     = oos_bar_idx % self.config.out_of_sample
            bars_until_next      = (
                (self.config.out_of_sample - bars_into_window)
                % self.config.out_of_sample
            ) or self.config.out_of_sample
            log.info(
                "[%s] Warmup: kept DB params (next OOS in %d bars) "
                "β=%.4f μ=%.4f σ=%.6f bars=%d",
                self._sid, bars_until_next,
                self._is_beta, self._is_mu, self._is_sigma,
                self._current_n,
            )

        # Default: first-ever run — run Johansen estimation now.
        else:
            self._current_n = len(self._prices_a)
            # For first-ever run, set last_processed_date to common[-2] 
            # to keep common[-1] pending for first live poll
            self._last_processed_date = common[-2].date()
            self._estimate(self._current_n)
            # Persist last processed date to DB immediately after estimation
            self._store.set_last_bar_date(self._sid, self._last_processed_date.isoformat())
            # Initialize chart with historical z-scores
            if self._is_beta is not None:
                self._init_chart_zscores()
            log.info(
                "[%s] Warmup: first-ever run — "
                "estimated at startup, common[-1]=%s pending for first live poll.",
                self._sid, common[-1].date(),
            )
        
        # For restart cases (DB params exist), last_processed_date is already loaded from DB
        # in _reconcile(), so don't overwrite it here

        # Seed _prev_z from DB-first, then fallback to price-buffer calculation.
        if not self._prev_z_seeded and self._last_processed_date is not None and self._is_beta is not None:
            z_seeded = False
            try:
                est = self._store.load_estimation(self._sid)
                if est and est.get("last_z_score") is not None:
                    self._prev_z = float(est["last_z_score"])
                    self._prev_z_seeded = True
                    z_seeded = True
                    log.info(
                        "[%s] Seeded _prev_z=%.4f from DB last_z_score",
                        self._sid, self._prev_z,
                    )
            except Exception as e:
                log.warning("[%s] DB _prev_z load failed: %s", self._sid, e)

            if not z_seeded:
                try:
                    ts = pd.Timestamp(self._last_processed_date)
                    if self._seed_df_a.index.tz is not None and ts.tzinfo is None:
                        ts = ts.tz_localize(self._seed_df_a.index.tz)
                    elif self._seed_df_a.index.tz is None and ts.tzinfo is not None:
                        ts = ts.tz_localize(None)
                    pa = float(self._seed_df_a.loc[ts, "Close"])
                    pb = float(self._seed_df_b.loc[ts, "Close"])
                    from src.engine.data.math_utils import log_spread, zscore_frozen
                    spread = log_spread(pa, pb, self._is_beta)
                    z = zscore_frozen(spread, self._is_mu, self._is_sigma)
                    self._prev_z = z
                    self._prev_z_seeded = True
                    log.info(
                        "[%s] Seeded _prev_z=%.4f from last_processed_date=%s "
                        "(pa=%.6f pb=%.6f β=%.4f μ=%.6f σ=%.8f spread=%.6f)",
                        self._sid, z, self._last_processed_date,
                        pa, pb, self._is_beta, self._is_mu, self._is_sigma, spread,
                    )
                except Exception as e:
                    log.warning("[%s] _prev_z seeding failed: %s", self._sid, e)

        log.info(
            "[%s] Warmup complete: %d bars  beta=%s  mu=%s  sigma=%s",
            self._sid, self._current_n,
            f"{self._is_beta:.4f}"  if self._is_beta  is not None else "None",
            f"{self._is_mu:.4f}"    if self._is_mu    is not None else "None",
            f"{self._is_sigma:.6f}" if self._is_sigma is not None else "None",
        )

    def _init_chart_zscores(self) -> None:
        """Backfill historical z-score rows and wire the chart renderer.
        
        Called exactly once — immediately after the first Johansen estimation
        fires on a first-ever run (no prior DB params).  Uses the seed
        DataFrames retained by warmup_from_dataframe.
        """
        from src.analysis.zscore_chart import backfill_gap_bars, write_zscore_json, make_chart_renderer
        
        if not hasattr(self, '_seed_df_a') or not hasattr(self, '_seed_df_b'):
            log.warning(
                "[%s] _init_chart_zscores: seed data unavailable — chart not initialised.",
                self._sid,
            )
            return
        if self._store._monitor_dir is None:
            log.warning(
                "[%s] _init_chart_zscores: monitor_dir not set — chart not initialised.",
                self._sid,
            )
            return
            
        try:
            n_written = backfill_gap_bars(
                strategy    = self,
                df_a        = self._seed_df_a,
                df_b        = self._seed_df_b,
                monitor_dir = self._store._monitor_dir,
                max_bars    = 120,
                max_date    = self._last_processed_date,  # exclude common[-1]
            )
            log.info("[%s] _init_chart_zscores: wrote %d historical z-score rows (up to %s).", 
                     self._sid, n_written, self._last_processed_date)
            write_zscore_json(self, self._store._monitor_dir, self._store)
            self._chart_renderer = make_chart_renderer(self, self._store._monitor_dir, self._store)
            log.info("[%s] Chart renderer wired.", self._sid)
        except Exception:
            log.exception("[%s] _init_chart_zscores failed — chart not initialised.", self._sid)

