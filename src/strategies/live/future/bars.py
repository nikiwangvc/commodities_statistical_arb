"""WFALiveFutureStrategyBars — external daily bar + intraday 5-min bar handling.

This module contains:
  * on_external_bar    — receive ratio-adjusted EOD bars from live_multi
  * on_5min_bar        — intraday 5-min bar handler (stoploss monitor)
  * on_bar             — T1 bar override for NautilusTrader path (not used)
  * _update_nav        — no-op placeholder (NAV handled externally)
"""

from __future__ import annotations

import datetime as _dt
import logging
from typing import Optional

import pandas as pd


log = logging.getLogger(__name__)


class WFALiveFutureStrategyBars:
    """Bar handlers for futures live strategy."""

    # ── receive EOD bar from live_multi ────────────────────────────────────

    def on_external_bar(self, symbol: str, bar_data: dict) -> None:
        """Receive one ratio-adjusted EOD bar dispatched by live_multi.

        Buffers the latest bar per leg.  When both legs arrive for the same
        trading date:
          1. Consume any T0-pending entry / exit at the opening price (T1).
          2. Call ``_process_wfa_bar`` to run IS/OOS estimation and signal
             logic on the closing price.
          3. Append a row to the per-strategy monitor CSV.

        Bars for already-processed dates are silently dropped so IB intraday
        updates do not trigger duplicate signal evaluations.
        """
        sym_a = self.config.instrument_id_a.split(".")[0]
        sym_b = self.config.instrument_id_b.split(".")[0]

        if symbol == sym_a:
            self._buf_bar_a = bar_data
        elif symbol == sym_b:
            self._buf_bar_b = bar_data
        else:
            return

        # Wait until both legs have a bar for the same date.
        if self._buf_bar_a is None or self._buf_bar_b is None:
            return
        if self._buf_bar_a.get("date") != self._buf_bar_b.get("date"):
            return

        bar_a = self._buf_bar_a
        bar_b = self._buf_bar_b
        self._buf_bar_a = None
        self._buf_bar_b = None

        date_str = bar_a["date"]
        try:
            date_val = pd.Timestamp(date_str).date()
        except Exception:
            log.warning("[%s] on_external_bar: unparseable date %r", self._sid, date_str)
            return

        # De-duplicate: skip dates already processed during warmup or previous bars.
        if self._last_processed_date is not None and date_val <= self._last_processed_date:
            log.debug(
                "[%s] on_external_bar: skipping already-processed date %s",
                self._sid, date_val,
            )
            return
        self._last_processed_date = date_val
        # Persist to DB so it survives restarts
        try:
            store = self._store
            if store is not None:
                store.set_last_bar_date(self._sid, date_val.isoformat())
        except Exception:
            log.warning("failed to store last_processed_date in DB", exc_info=True)
            return

        price_a = float(bar_a["close"])
        price_b = float(bar_b["close"])
        if price_a <= 0.0 or price_b <= 0.0:
            return

        # Run core WFA bar logic (estimation + z-score + signal).
        # TWAP is scheduled immediately when a signal fires (same bar, no T0/T1 delay).
        self._process_wfa_bar(price_a, price_b, date_val)

        # Persist z-score to DB after processing (separate from date-only call above).
        if self._is_beta is not None and self.rec_zscores:
            z = self.rec_zscores[-1]
            if isinstance(z, (int, float)) and not (isinstance(z, float) and z != z):
                try:
                    self._store.set_last_bar_date(self._sid, date_val.isoformat(), z)
                except Exception:
                    log.warning("failed to store z_score in DB", exc_info=True)

    # ── intraday 5-min bar handler ────────────────────────────────────────

    def on_5min_bar(
        self,
        sym:    str,
        bar:    dict,
        bid_a:  float,
        ask_a:  float,
        bid_b:  float,
        ask_b:  float,
    ) -> None:
        """Called on every live 5-min bar for either leg of this strategy.

        """
        mid_a = (bid_a + ask_a) / 2.0 if (bid_a > 0 and ask_a > 0) else 0.0
        mid_b = (bid_b + ask_b) / 2.0 if (bid_b > 0 and ask_b > 0) else 0.0

        if self._tranches and mid_a > 0.0 and mid_b > 0.0:
            today = _dt.date.today()
            triggered = self._check_stop_loss_z(mid_a, mid_b, date_val=today)
            if triggered:
                log.info(
                    "[%s] on_5min_bar: intraday stoploss triggered at mid_a=%.4f mid_b=%.4f",
                    self._sid, mid_a, mid_b,
                )
