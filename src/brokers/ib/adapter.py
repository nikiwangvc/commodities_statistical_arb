"""IBAdapter — thin ib_insync wrapper for live futures trading.

Exposes a minimal interface for TwapExecutor and WFALiveFutureStrategy:
  connect / disconnect
  register_symbol(symbol, exchange)     — register exchange mapping
  get_account_value() -> float          — NAV in USD
  get_open_positions() -> list[dict]
  place_market_order(symbol, exchange, side, qty) -> order_id
  place_limit_order(symbol, exchange, side, qty, price) -> order_id
  cancel_order(order_id)
  subscribe_daily_bars(symbol, exchange, callback)
  get_last_price(symbol, exchange) -> float

TwapExecutor calls ``place_market_order(symbol, exchange, side, qty)`` via
a closure captured in each TWAP entry's ``place_fn``.  The exchange is
captured from the strategy's ``exchange_a`` / ``exchange_b`` fields, so the
adapter itself does not need to look up exchanges per-symbol.

IB port reference
-----------------
  7497  TWS paper trading
  7496  TWS live trading
  4002  IB Gateway paper trading
  4001  IB Gateway live trading
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable, Optional

log = logging.getLogger(__name__)


class IBAdapter:
    """Thin ib_insync wrapper for IB futures live trading."""

    def __init__(self) -> None:
        self._ib = None                         # ib_insync.IB, created on connect()
        self._bar_callbacks: list[Callable] = []
        # key → (bars_obj, handler) for subscribe_eod_bars subscriptions
        self._subscriptions: dict[str, tuple] = {}
        # Cache qualified contracts to avoid a qualifyContracts() API call on
        # every TWAP slice.  Key: (symbol, exchange).  Invalidate on roll via
        # clear_contract_cache().
        self._contract_cache: dict[tuple, object] = {}

        # Connection watchdog state
        self._host: str = "127.0.0.1"
        self._port: int = 7497
        self._client_id: int = 1
        self._hb_task: asyncio.Task | None = None

    # ── connection ────────────────────────────────────────────────────────

    def connect(
        self,
        host:      str = "127.0.0.1",
        port:      int = 7497,
        client_id: int = 1,
    ) -> None:
        """Connect to TWS / IB Gateway (blocking)."""
        try:
            import ib_insync as ibi
        except ImportError as exc:
            raise ImportError(
                "ib_insync is required for futures live trading."
            ) from exc

        self._ib = ibi.IB()
        self._ib.connect(host, port, clientId=client_id, readonly=False)
        log.info("IBAdapter connected to %s:%d (client_id=%d)", host, port, client_id)

    async def async_connect(
        self,
        host:      str = "127.0.0.1",
        port:      int = 7497,
        client_id: int = 1,
    ) -> None:
        """Connect to TWS / IB Gateway from inside a running asyncio event loop."""
        try:
            import ib_insync as ibi
        except ImportError as exc:
            raise ImportError(
                "ib_insync is required for futures live trading."
            ) from exc

        self._host = host
        self._port = port
        self._client_id = client_id
        self._ib = ibi.IB()
        await self._ib.connectAsync(host, port, clientId=client_id, readonly=False)
        log.info("IBAdapter connected to %s:%d (client_id=%d)", host, port, client_id)

    def disconnect(self) -> None:
        if self._hb_task is not None and not self._hb_task.done():
            self._hb_task.cancel()
            self._hb_task = None
        if self._ib and self._ib.isConnected():
            self._ib.disconnect()
            log.info("IBAdapter disconnected.")
        self._contract_cache.clear()

    def clear_contract_cache(self, symbol: str, exchange: str) -> None:
        """Evict a cached contract after a roll so the next order re-qualifies."""
        key = (symbol, exchange)
        if self._contract_cache.pop(key, None) is not None:
            log.debug("Contract cache evicted: %s/%s", symbol, exchange)

    async def start_watchdog(self, on_fatal: Callable[[], None]) -> None:
        """Start a background coroutine that monitors the IB connection.

        On disconnect, attempts reconnect with exponential backoff
        (max 5 retries).  After all retries fail, calls ``on_fatal`` callback.
        """
        self._hb_task = asyncio.create_task(self._watchdog_loop(on_fatal))

    async def _watchdog_loop(self, on_fatal: Callable[[], None]) -> None:
        import ib_insync as ibi
        max_reconnects = 5
        delay = 1.0
        while True:
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                return

            if self._ib and self._ib.isConnected():
                continue

            log.error("IB connection lost — attempting reconnect ...")
            for attempt in range(1, max_reconnects + 1):
                try:
                    self._ib = ibi.IB()
                    await self._ib.connectAsync(
                        self._host, self._port, clientId=self._client_id, readonly=False
                    )
                    log.info("IB reconnected on attempt %d.", attempt)
                    break
                except Exception as exc:
                    log.warning("IB reconnect attempt %d failed: %s", attempt, exc)
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 30)
            else:
                log.critical(
                    "IB reconnect FAILED after %d attempts.  Shutting down.",
                    max_reconnects,
                )
                on_fatal()
                return

    def _get_qualified_contract(self, symbol: str, exchange: str) -> object:
        """Return a cached qualified Future contract, qualifying once if needed."""
        import ib_insync as ibi
        key = (symbol, exchange)
        contract = self._contract_cache.get(key)
        if contract is None:
            contract = ibi.Future(symbol=symbol, exchange=exchange)
            self._ib.qualifyContracts(contract)
            self._contract_cache[key] = contract
            log.debug("Contract qualified and cached: %s/%s conId=%s", symbol, exchange, contract.conId)
        return contract

    # ── account ───────────────────────────────────────────────────────────

    def get_account_value(
        self, tag: str = "NetLiquidation", currency: str = "USD"
    ) -> float:
        """Return account NAV (NetLiquidation) in USD."""
        if not self._ib:
            return 0.0
        for v in self._ib.accountValues():
            if v.tag == tag and v.currency == currency:
                return float(v.value)
        return 0.0

    def get_open_positions(self) -> list[dict]:
        """Return [{symbol, exchange, qty, avg_cost}] for all open positions."""
        if not self._ib:
            return []
        return [
            {
                "symbol":   pos.contract.symbol,
                "exchange": getattr(pos.contract, "exchange", ""),
                "qty":      float(pos.position),
                "avg_cost": float(pos.avgCost),
            }
            for pos in self._ib.positions()
        ]

    # ── orders ────────────────────────────────────────────────────────────

    def place_market_order(
        self,
        symbol:   str,
        exchange: str,
        side:     str,    # "BUY" or "SELL"
        qty:      float,
    ) -> str:
        """Place a plain MKT order for a futures contract."""
        if not self._ib:
            raise RuntimeError("IBAdapter is not connected.")
        import ib_insync as ibi

        contract = self._get_qualified_contract(symbol, exchange)
        order   = ibi.MarketOrder(action=side, totalQuantity=int(qty))
        trade   = self._ib.placeOrder(contract, order)
        oid     = str(trade.order.orderId)
        log.info(
            "IBAdapter MKT: %s %s %d @ %s → id=%s", side, symbol, int(qty), exchange, oid
        )
        return oid

    def place_limit_order(
        self,
        symbol:   str,
        exchange: str,
        side:     str,
        qty:      float,
        price:    float,
    ) -> str:
        """Place a LMT order."""
        if not self._ib:
            raise RuntimeError("IBAdapter is not connected.")
        import ib_insync as ibi

        contract = self._get_qualified_contract(symbol, exchange)
        order = ibi.LimitOrder(action=side, totalQuantity=int(qty), lmtPrice=price)
        trade = self._ib.placeOrder(contract, order)
        oid   = str(trade.order.orderId)
        log.info(
            "IBAdapter LMT: %s %s %d @ %.4f %s → id=%s",
            side, symbol, int(qty), price, exchange, oid,
        )
        return oid

    def place_roll_combo_order(
        self,
        old_contract,          # qualified ib_insync.Future (expiring / being closed)
        new_contract,          # qualified ib_insync.Future (next month / being opened)
        close_side: str,       # "SELL" if long the expiring leg, "BUY" if short
        qty: float,
    ) -> str:
        """Place an atomic IB calendar-spread (BAG) combo order to roll a position.

        An IB BAG order submits both legs simultaneously as a spread, eliminating
        the execution gap of two independent orders.

        The combo is always quoted as:
            action="BUY"  on the BAG contract itself.
        Individual leg actions encode the direction:
            close_side on old_contract  (e.g. SELL to exit a long)
            open_side  on new_contract  (BUY  to re-enter long in next month)

        IB prices the spread as  new_close - old_close  (the roll cost).
        A MKT order on the BAG is filled at the prevailing bid/ask of that spread.

        Parameters
        ----------
        old_contract : Qualified ib_insync.Future for the expiring front month.
        new_contract : Qualified ib_insync.Future for the next month.
        close_side   : ``"SELL"`` when the position being rolled is long;
                       ``"BUY"``  when the position being rolled is short.
        qty          : Absolute number of contracts to roll (positive integer).

        Returns
        -------
        str  IB order ID of the placed combo trade.
        """
        if not self._ib:
            raise RuntimeError("IBAdapter is not connected.")
        import ib_insync as ibi

        # Qualify both contracts so conId is populated.
        self._ib.qualifyContracts(old_contract, new_contract)

        open_side = "BUY" if close_side == "SELL" else "SELL"

        # Build the two-leg combo (BAG) contract.
        leg_close = ibi.ComboLeg(
            conId    = old_contract.conId,
            ratio    = 1,
            action   = close_side,
            exchange = old_contract.exchange,
        )
        leg_open = ibi.ComboLeg(
            conId    = new_contract.conId,
            ratio    = 1,
            action   = open_side,
            exchange = new_contract.exchange,
        )

        combo = ibi.Contract(
            symbol     = old_contract.symbol,
            secType    = "BAG",
            currency   = getattr(old_contract, "currency", "USD"),
            exchange   = old_contract.exchange,
            comboLegs  = [leg_close, leg_open],
        )

        # Market order on the spread — fills at the prevailing spread bid/ask.
        order = ibi.MarketOrder(action="BUY", totalQuantity=int(qty))
        trade = self._ib.placeOrder(combo, order)
        oid   = str(trade.order.orderId)
        log.info(
            "IBAdapter ROLL COMBO: %s  %s→%s  close=%s open=%s  qty=%d → id=%s",
            old_contract.symbol,
            getattr(old_contract, "lastTradeDateOrContractMonth", "?"),
            getattr(new_contract, "lastTradeDateOrContractMonth", "?"),
            close_side, open_side, int(qty), oid,
        )
        return oid

    def place_spread_combo_order(
        self,
        symbol_a:   str,
        exchange_a: str,
        side_a:     str,
        qty_a:      int,
        symbol_b:   str,
        exchange_b: str,
        side_b:     str,
        qty_b:      int,
    ) -> str:
        """Place an atomic IB BAG (combo) spread order for both legs of a stat-arb pair.

        Uses unqualified contracts (IB resolves to the front-month expiry for each
        symbol), so no external contract objects are required.  Each slice of a TWAP
        should call this instead of two sequential ``place_market_order`` calls to
        eliminate the leg-by-leg execution gap.

        The BAG contract uses integer ratios derived from ``qty_a`` and ``qty_b``:
            leg_a.ratio = qty_a // gcd(qty_a, qty_b)
            leg_b.ratio = qty_b // gcd(qty_a, qty_b)
            totalQuantity = gcd(qty_a, qty_b)

        Parameters
        ----------
        symbol_a / exchange_a / side_a / qty_a : Leg A spec (positive integer qty).
        symbol_b / exchange_b / side_b / qty_b : Leg B spec (positive integer qty).

        Returns
        -------
        str  IB order ID of the placed combo trade.
        """
        if not self._ib:
            raise RuntimeError("IBAdapter is not connected.")
        import ib_insync as ibi
        from math import gcd

        qty_a = max(1, int(round(qty_a)))
        qty_b = max(1, int(round(qty_b)))

        # Use cached qualified contracts (avoids a round-trip to TWS per slice).
        con_a = self._get_qualified_contract(symbol_a, exchange_a)
        con_b = self._get_qualified_contract(symbol_b, exchange_b)

        g = gcd(qty_a, qty_b)
        leg_a = ibi.ComboLeg(
            conId    = con_a.conId,
            ratio    = qty_a // g,
            action   = side_a,
            exchange = exchange_a,
        )
        leg_b = ibi.ComboLeg(
            conId    = con_b.conId,
            ratio    = qty_b // g,
            action   = side_b,
            exchange = exchange_b,
        )

        # Use SMART routing for cross-exchange combos; primary exchange otherwise.
        bag_exchange = "SMART" if exchange_a != exchange_b else exchange_a
        combo = ibi.Contract(
            symbol    = symbol_a,   # IB requires a non-empty symbol on BAG contracts
            secType   = "BAG",
            currency  = "USD",
            exchange  = bag_exchange,
            comboLegs = [leg_a, leg_b],
        )

        order = ibi.MarketOrder(action="BUY", totalQuantity=g)
        trade = self._ib.placeOrder(combo, order)
        oid   = str(trade.order.orderId)
        log.info(
            "IBAdapter SPREAD COMBO: %s(%s)%s×%d + %s(%s)%s×%d → id=%s",
            symbol_a, exchange_a, side_a, qty_a,
            symbol_b, exchange_b, side_b, qty_b,
            oid,
        )
        return oid

    def cancel_order(self, order_id: str) -> None:
        if not self._ib:
            return
        import ib_insync as ibi
        ibi_order           = ibi.Order()
        ibi_order.orderId   = int(order_id)
        self._ib.cancelOrder(ibi_order)
        log.info("IBAdapter cancelled order %s", order_id)

    # ── data ─────────────────────────────────────────────────────────────

    def get_last_price(self, symbol: str, exchange: str) -> Optional[float]:
        """Return the last trade price without blocking the asyncio event loop.

        Uses IB's ticker snapshot: requests market data, reads the cached
        ``last`` price immediately (ib_insync populates it synchronously on
        the event loop for already-connected sessions), then cancels the
        subscription.  Never sleeps.
        """
        if not self._ib:
            return None
        import ib_insync as ibi
        contract = self._get_qualified_contract(symbol, exchange)
        ticker = self._ib.reqMktData(contract, "", False, False)
        # Tick data may already be present in the cached ticker; if not, a
        # single loop pass via pendingTickers() will populate it.
        self._ib.waitOnUpdate(timeout=0.1)
        price = ticker.last
        self._ib.cancelMktData(contract)
        if price is not None and price > 0:
            return float(price)
        # Fall back to midpoint of bid/ask if last trade is unavailable.
        bid = ticker.bid
        ask = ticker.ask
        if bid and ask and bid > 0 and ask > 0:
            return float((bid + ask) / 2)
        return None

    def run_event_loop(self) -> None:
        """Block and run the ib_insync event loop (used by live_multi.py)."""
        if not self._ib:
            raise RuntimeError("IBAdapter is not connected.")
        self._ib.run()


    # ── 5-minute bar subscription ───────────────────────────────────────

    async def subscribe_5min_bars_async(
        self,
        symbol:   str,
        exchange: str,
        contract,                                   # qualified ib_insync.Future
        callback: Callable[[list[dict]], None],     # fires every 5 min with all daily bars
        sub_key:  Optional[str] = None,
    ) -> str:
        """Poll last 5 daily bars every 5 minutes (clock-aligned) and deliver them.

        Every poll fetches ``8 D`` of daily bars with ``useRTH=True`` so IB
        returns the same OHLCV data used in backtesting.  The last bar in the
        returned list is the *incomplete* (in-progress) current day; the
        second-to-last is the most recently closed day.

        All bars (including the incomplete current bar) are forwarded to the
        callback on every poll.  The runner is responsible for detecting
        whether a new closed daily bar has appeared and routing accordingly.

        Callback receives::

            list[dict]  — newest last; last entry is incomplete current bar
            Each dict: {"symbol": str, "date": str (YYYY-MM-DD),
                        "open": float, "high": float, "low": float,
                        "close": float, "volume": float}

        Returns the subscription key (use with :meth:`cancel_eod_subscription`).
        """
        import asyncio
        import datetime as _dt

        if not self._ib:
            raise RuntimeError("IBAdapter is not connected.")

        key   = sub_key or f"{symbol}_5min"
        _stop: asyncio.Event = asyncio.Event()

        # ── helpers ───────────────────────────────────────────────────────

        async def _fetch() -> list:
            return await asyncio.wait_for(
                self._ib.reqHistoricalDataAsync(
                    contract,
                    endDateTime="",
                    durationStr="8 D",       # 8-day window → ≥5 completed days
                    barSizeSetting="1 day",
                    whatToShow="TRADES",
                    useRTH=True,
                    formatDate=1,
                    keepUpToDate=False,
                ),
                timeout=30,
            )

        def _bar_to_dict(bar) -> dict:
            d = bar.date
            if hasattr(d, "isoformat"):
                date_str = d.isoformat()[:10]
            elif hasattr(d, "strftime"):
                date_str = d.strftime("%Y-%m-%d")
            else:
                date_str = str(d)[:10]
            return {
                "symbol": symbol,
                "date":   date_str,
                "open":   float(bar.open),
                "high":   float(bar.high),
                "low":    float(bar.low),
                "close":  float(bar.close),
                "volume": float(bar.volume),
            }

        # ── polling coroutine ─────────────────────────────────────────────

        async def _poller() -> None:
            while not _stop.is_set():
                # Sleep until next 5-min wall-clock boundary + 15 s buffer.
                now        = _dt.datetime.utcnow()
                secs_past  = (now.minute % 5) * 60 + now.second + now.microsecond / 1e6
                secs_sleep = (5 * 60 - secs_past) + 15
                if secs_sleep < 5:
                    secs_sleep += 5 * 60     # avoid immediate re-fire at top of loop
                try:
                    await asyncio.wait_for(_stop.wait(), timeout=secs_sleep)
                    return   # stop requested
                except asyncio.TimeoutError:
                    pass

                if _stop.is_set():
                    return

                try:
                    bars = await _fetch()
                except Exception:
                    log.exception("[%s] daily-bar poll fetch failed — skipping cycle", symbol)
                    continue

                if not bars:
                    log.warning("[%s] daily-bar poll: IB returned no bars", symbol)
                    continue

                bar_dicts = [_bar_to_dict(b) for b in bars]
                # Keep only the last 5 bars (window may include non-trading days).
                bar_dicts = bar_dicts[-5:] if len(bar_dicts) > 5 else bar_dicts

                last_closed = bar_dicts[-2]["date"] if len(bar_dicts) >= 2 else "n/a"
                current_close = bar_dicts[-1]["close"]
                log.info(
                    "[%s] daily-bar poll: %d bars  last_closed=%s  current_close=%.4f",
                    symbol, len(bar_dicts), last_closed, current_close,
                )
                callback(bar_dicts)

        task = asyncio.ensure_future(_poller())

        def _on_task_done(fut: "asyncio.Future") -> None:
            if not fut.cancelled() and fut.exception() is not None:
                log.error(
                    "[%s] daily-bar poller exited unexpectedly: %s",
                    symbol, fut.exception(),
                )

        task.add_done_callback(_on_task_done)
        self._subscriptions[key] = (task, _stop)
        log.info("IBAdapter subscribed to daily-bar poll: %s (%s) key=%s", symbol, exchange, key)
        return key

    async def get_daily_bars_async(
        self,
        symbol:        str,
        exchange:      str,
        contract,                      # qualified ib_insync.Future
        lookback_days: int = 5,
    ) -> list[dict]:
        """Fetch the last ``lookback_days`` completed daily bars from IB.

        Returns a list of bar dicts (newest last) with keys:
        date (str YYYY-MM-DD), open, high, low, close, volume.
        The current (possibly incomplete) trading day is excluded.
        """
        if not self._ib:
            return []
        import datetime as _dt
        duration = f"{max(lookback_days + 3, 5)} D"  # extra buffer for non-trading days
        bars = await self._ib.reqHistoricalDataAsync(
            contract,
            endDateTime="",
            durationStr=duration,
            barSizeSetting="1 day",
            whatToShow="TRADES",
            useRTH=True,
            formatDate=1,
            keepUpToDate=False,
        )
        today = _dt.datetime.utcnow().date()
        result = []
        for b in bars:
            date_obj = b.date
            if hasattr(date_obj, "date"):
                bar_date = date_obj.date()
            else:
                try:
                    bar_date = _dt.date.fromisoformat(str(date_obj))
                except ValueError:
                    continue
            if bar_date >= today:
                continue  # skip today's partial bar
            result.append({
                "symbol": symbol,
                "date":   bar_date.isoformat(),
                "open":   float(b.open),
                "high":   float(b.high),
                "low":    float(b.low),
                "close":  float(b.close),
                "volume": float(b.volume),
            })
        return result[-lookback_days:]
