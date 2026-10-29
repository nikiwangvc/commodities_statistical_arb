"""LiveContractManager — continuous BACKWARD ratio-adjusted series for live futures trading.

On startup, builds a fresh backward ratio-adjusted front-month continuous price series
directly from IB (no offline CSV required), using the same ``make_continuous_ratio``
pipeline that ``download_futures_continuous_ratio.py`` uses for backtesting.

The manager then tracks roll events in real time so the running series stays
consistent with the historical series used during strategy warm-up.

Roll conditions (first to trigger wins):
  1. Calendar gate  : today >= front_expiry - roll_days
  2. Volume crossover: back-contract daily volume > front-contract daily volume

On roll, the cumulative BACKWARD adjustment factor is updated:
    adj_factor *= (back_close_at_roll / front_close_at_roll)
All subsequent raw prices are multiplied by ``adj_factor`` before being passed
to the strategy, keeping the live series continuous (anchored to the current
price level) with the warm-up history.

Usage
-----
    mgr = LiveContractManager(ib=ib_obj, symbol="ES", exchange="CME")
    front_df, back_df = mgr.build_initial_series(years=2)
    # mgr.current_front  — ib_insync.Future for the active front-month contract
    # mgr.current_back   — ib_insync.Future for the active back-month contract
    # mgr.adj_factor     — current running ratio (starts at 1.0)

    # In the bar callback:
    rolled = mgr.on_new_bar(date, front_close, front_vol, back_close, back_vol)
    adj_close = mgr.adjust_price(raw_close)
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, date as date_t
from pathlib import Path
from typing import Optional

log = logging.getLogger(__name__)


class LiveContractManager:
    """Manages the continuous ratio-adjusted price series for one futures symbol."""

    def __init__(
        self,
        ib,                       # connected ib_insync.IB instance
        symbol:       str,
        exchange:     str,
        roll_days:    int = 5,
        duration_str: str = "6 M",
        store=None,               # Optional StateStore for roll persistence
        leg_id:       str = "",   # e.g. "GC_GC2" — used as DB key
    ) -> None:
        self._ib          = ib
        self.symbol       = symbol
        self.exchange     = exchange
        self.roll_days    = roll_days
        self.duration_str = duration_str
        self._store       = store
        self.leg_id       = leg_id

        # Cumulative price-ratio adjustment (1.0 = no adjustment yet applied).
        self.adj_factor: float = 1.0

        # Currently active contracts (set by build_initial_series).
        self.current_front = None   # ib_insync.Future
        self.current_back  = None   # ib_insync.Future

        # Full contract chain (DataFrame with columns: expiry, contract).
        self._chain = None

        # Date of the most recent successful roll.  Used to prevent re-rolling
        # on the same date (e.g. duplicate catchup bars) or on earlier dates
        # (e.g. replay of historical daily bars during warmup).
        self._last_roll_date: Optional[date_t] = None

    # ── public API ────────────────────────────────────────────────────────

    def build_initial_series(
        self,
        years:    int  = 2,
        tmp_dir:  Optional[Path] = None,
        force:    bool = False,
    ):
        """Build a fresh continuous ratio-adjusted series from IB.

        Parameters
        ----------
        years    : Years of history to include in the series.
        tmp_dir  : Optional directory for caching per-contract raw data.
        force    : Re-download cached contract data even if it exists.

        Returns
        -------
        (front_df, back_df) : DataFrames with columns
            [date, open, high, low, close, volume] sorted ascending.
            ``date`` is a datetime column (not index).
        """
        from src.brokers.ib.continuous import make_continuous_ratio
        from src.brokers.ib.continuous.discovery import get_contract_chain

        log.info(
            "[%s] Building %d-year continuous series from IB (roll_days=%d) ...",
            self.symbol, years, self.roll_days,
        )
        front_df, back_df = make_continuous_ratio(
            self._ib,
            symbol       = self.symbol,
            exchange     = self.exchange,
            years        = years,
            roll_days    = self.roll_days,
            tmp_dir      = tmp_dir,
            force        = force,
            duration_str = self.duration_str,
            method       = "ratio",
        )

        if front_df.empty or back_df.empty:
            raise RuntimeError(
                f"[{self.symbol}] make_continuous_ratio returned an empty series."
            )

        log.info(
            "[%s] Series built: front=%d bars  back=%d bars",
            self.symbol, len(front_df), len(back_df),
        )

        # Discover the full chain to identify current front/back contracts.
        self._chain = get_contract_chain(
            self._ib, self.symbol, self.exchange, years_back=2
        )
        self._identify_current_contracts()

        return front_df, back_df

    async def build_initial_series_async(
        self,
        years:    int  = 2,
        tmp_dir:  Optional[Path] = None,
        force:    bool = False,
    ):
        """Async version of :meth:`build_initial_series`.

        Uses ``make_continuous_ratio_async`` and ``get_contract_chain_async``
        so all IB requests are awaited through the running event loop instead
        of blocking it.  Call this from ``_run_future_async`` in live_multi.py.

        Roll history
        ------------
        When ``self._store`` and ``self.leg_id`` are set:
          * Historical roll events from the stitcher are saved to DB
            (INSERT OR IGNORE — safe to call on every restart).
          * ``adj_factor`` and ``_last_roll_date`` are restored from the DB
            record so live roll tracking stays consistent across restarts.
        """
        from src.brokers.ib.continuous.maker import make_continuous_ratio_async
        from src.brokers.ib.continuous.discovery import get_contract_chain_async

        log.info(
            "[%s] Building %d-year continuous series from IB (roll_days=%d) ...",
            self.symbol, years, self.roll_days,
        )

        # Load DB roll history BEFORE stitching so we can feed the exact
        # historical roll schedule back to the stitcher (reproducibility).
        db_events: list[dict] = []
        if self._store is not None and self.leg_id:
            db_events = self._store.load_roll_history(self.leg_id)
            if db_events:
                log.info(
                    "[%s] Using %d DB roll events as forced roll schedule.",
                    self.symbol, len(db_events),
                )

        result = await make_continuous_ratio_async(
            self._ib,
            symbol        = self.symbol,
            exchange      = self.exchange,
            years         = years,
            roll_days     = self.roll_days,
            tmp_dir       = tmp_dir,
            force         = force,
            duration_str  = self.duration_str,
            method        = "ratio",
            _return_events= True,
            forced_rolls  = db_events if db_events else None,
        )
        front_df, back_df, hist_events = result

        if front_df.empty or back_df.empty:
            raise RuntimeError(
                f"[{self.symbol}] make_continuous_ratio returned an empty series."
            )

        log.info(
            "[%s] Series built: front=%d bars  back=%d bars",
            self.symbol, len(front_df), len(back_df),
        )

        self._chain = await get_contract_chain_async(
            self._ib, self.symbol, self.exchange, years_back=2
        )
        self._identify_current_contracts()

        # ── persist / restore roll history ───────────────────────────────
        if self._store is not None and self.leg_id:
            # Save all historical events from this build run.
            # INSERT OR IGNORE ensures duplicates from prior restarts are dropped.
            for ev in hist_events:
                self._store.save_roll_event(
                    leg_id        = self.leg_id,
                    roll_date     = ev["roll_date"],
                    reason        = ev["reason"],
                    front_expiry  = ev["front_expiry"],
                    front_local   = ev["front_local"],
                    back_expiry   = ev["back_expiry"],
                    back_local    = ev["back_local"],
                    adj_ratio     = ev["adj_ratio"],
                    cum_adj_factor= ev["cum_adj_factor"],
                )
            # Restore running state from DB (may include live rolls from
            # a previous session that are newer than the stitcher's history).
            latest = self._store.get_latest_roll(self.leg_id)
            if latest:
                # Use the DB cum_adj_factor as the authoritative live baseline.
                self.adj_factor     = float(latest["cum_adj_factor"])
                roll_date_str = latest["roll_date"]
                try:
                    from datetime import date as _date
                    self._last_roll_date = _date.fromisoformat(roll_date_str)
                except Exception:
                    self._last_roll_date = None

                # Advance the chain to match the live position recorded in DB.
                # _identify_current_contracts() finds the first calendar-valid
                # front, which may be the PRE-ROLL contract when a volume roll
                # fired early.  Walk forward until current_front matches
                # latest["back_expiry"] (the new front recorded at roll time).
                latest_back = latest.get("back_expiry", "")
                if latest_back and self.current_front is not None:
                    advances = 0
                    while (
                        advances < 10
                        and self.current_front.lastTradeDateOrContractMonth != latest_back
                    ):
                        self._advance_chain()
                        advances += 1
                    if advances:
                        log.info(
                            "[%s] Chain advanced %d step(s) to match DB: "
                            "front=%s  back=%s",
                            self.symbol, advances,
                            getattr(self.current_front, "lastTradeDateOrContractMonth", "?"),
                            getattr(self.current_back,  "lastTradeDateOrContractMonth", "N/A"),
                        )

                log.info(
                    "[%s] Roll history restored from DB: %d events, "
                    "latest=%s (%s), cum_adj=%.6f",
                    self.symbol,
                    len(self._store.load_roll_history(self.leg_id)),
                    roll_date_str,
                    latest.get("reason", ""),
                    self.adj_factor,
                )
            else:
                log.info(
                    "[%s] No roll history in DB yet — %d historical events saved.",
                    self.symbol, len(hist_events),
                )

        return front_df, back_df

    def on_new_bar(
        self,
        date:        datetime,
        front_close: float,
        front_vol:   float,
        back_close:  float,
        back_vol:    float,
    ) -> bool:
        """Check roll conditions and execute a roll if triggered.

        Call once per trading session after both front and back bars have
        arrived for the same date.

        Parameters
        ----------
        date        : Trading date of the bars.
        front_close : Closing price of the current front-month contract (raw).
        front_vol   : Volume of the current front-month contract.
        back_close  : Closing price of the current back-month contract (raw).
        back_vol    : Volume of the current back-month contract.

        Returns
        -------
        True if a roll was executed, False otherwise.
        """
        if self.current_front is None:
            return False

        # Never re-roll on a date we have already processed (handles catchup
        # bars being replayed and duplicate daily-bar dispatches).
        bar_date = date.date() if isinstance(date, datetime) else date
        if self._last_roll_date is not None and bar_date <= self._last_roll_date:
            return False

        front_expiry = self._parse_expiry(self.current_front)
        if front_expiry is None:
            return False

        roll_gate        = front_expiry - timedelta(days=self.roll_days)
        calendar_trigger = date >= roll_gate
        # Volume crossover only meaningful when a back contract actually exists.
        volume_trigger   = (
            self.current_back is not None
            and front_vol > 0
            and back_vol > 0
            and back_vol > front_vol
        )

        if not (calendar_trigger or volume_trigger):
            return False

        trigger = "calendar" if calendar_trigger else "volume"
        log.info(
            "[%s] Roll triggered (%s): date=%s front_vol=%.4f front_close=%.4f back_vol=%.4f back_close=%.4f "
            "adj_before=%.6f",
            self.symbol, trigger, date.date(), front_vol, front_close, back_vol, back_close, self.adj_factor,
        )

        # Capture old contracts before advancing the chain.
        old_front = self.current_front
        old_back  = self.current_back

        # Update the running BACKWARD adjustment factor so future raw prices
        # connect smoothly to the historical series anchored at current level.
        if front_close > 1e-12:
            self.adj_factor *= back_close / front_close

        self._advance_chain()

        self._last_roll_date = bar_date

        # ── persist live roll event ───────────────────────────────────────
        if self._store is not None and self.leg_id and old_front is not None:
            new_front = self.current_front
            self._store.save_roll_event(
                leg_id        = self.leg_id,
                roll_date     = bar_date.isoformat(),
                reason        = trigger,
                front_expiry  = old_front.lastTradeDateOrContractMonth,
                front_local   = getattr(old_front, "localSymbol", ""),
                back_expiry   = (new_front.lastTradeDateOrContractMonth
                                 if new_front is not None else ""),
                back_local    = getattr(new_front, "localSymbol", "")
                                 if new_front is not None else "",
                adj_ratio     = back_close / front_close if front_close > 1e-12 else 1.0,
                cum_adj_factor= self.adj_factor,
            )

        log.info(
            "[%s] Roll complete: adj_factor=%.6f new_front=%s",
            self.symbol, self.adj_factor,
            getattr(self.current_front, "lastTradeDateOrContractMonth", "N/A"),
        )
        return True

    def adjust_price(self, raw_price: float) -> float:
        """Apply the running ratio adjustment to a raw contract price."""
        return raw_price * self.adj_factor

    def adjust_bar(self, bar: dict) -> dict:
        """Return a new bar dict with all OHLC prices ratio-adjusted."""
        return {
            **bar,
            "open":  self.adjust_price(float(bar.get("open",  bar.get("close", 0)))),
            "high":  self.adjust_price(float(bar.get("high",  bar.get("close", 0)))),
            "low":   self.adjust_price(float(bar.get("low",   bar.get("close", 0)))),
            "close": self.adjust_price(float(bar.get("close", 0))),
        }

    # ── internal helpers ─────────────────────────────────────────────────

    def _identify_current_contracts(self) -> None:
        """Set current_front and current_back from the contract chain."""
        if self._chain is None or self._chain.empty:
            raise RuntimeError(
                f"[{self.symbol}] Contract chain is empty; cannot identify front/back."
            )

        now       = datetime.now()
        roll_gate = now + timedelta(days=self.roll_days)

        # Front: the nearest contract whose expiry is still far enough away to
        # trade (i.e., not inside the roll window).  Fall back to the two
        # nearest expiries if all are inside the roll window.
        future = self._chain[self._chain["expiry"] > roll_gate]
        if future.empty:
            future = self._chain[self._chain["expiry"] > now]
        if future.empty:
            raise RuntimeError(
                f"[{self.symbol}] No future contracts found in the chain."
            )

        self.current_front = future.iloc[0]["contract"]
        self.current_back  = future.iloc[1]["contract"] if len(future) >= 2 else None

        log.info(
            "[%s] Identified: front=%s  back=%s",
            self.symbol,
            getattr(self.current_front, "lastTradeDateOrContractMonth", "?"),
            getattr(self.current_back,  "lastTradeDateOrContractMonth", "N/A"),
        )

    def _advance_chain(self) -> None:
        """After a roll: back becomes the new front, discover the next back."""
        if self.current_back is None:
            log.warning("[%s] Roll advance: current_back is None, cannot advance.", self.symbol)
            return

        # Back becomes front.
        self.current_front = self.current_back

        # Find the next contract in the chain after the new front.
        if self._chain is None:
            self.current_back = None
            return

        new_front_expiry = self._parse_expiry(self.current_front)
        if new_front_expiry is None:
            self.current_back = None
            return

        after = self._chain[self._chain["expiry"] > new_front_expiry]
        self.current_back = after.iloc[0]["contract"] if not after.empty else None

        log.info(
            "[%s] Chain advanced: new_front=%s  new_back=%s",
            self.symbol,
            getattr(self.current_front, "lastTradeDateOrContractMonth", "?"),
            getattr(self.current_back,  "lastTradeDateOrContractMonth", "N/A"),
        )

    @staticmethod
    def _parse_expiry(contract) -> Optional[datetime]:
        """Parse an ib_insync Future's lastTradeDateOrContractMonth to datetime."""
        try:
            raw = contract.lastTradeDateOrContractMonth
            if len(raw) == 6:
                raw = raw + "15"
            return datetime.strptime(raw[:8], "%Y%m%d")
        except Exception:
            return None
