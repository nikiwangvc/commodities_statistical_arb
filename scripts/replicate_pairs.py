#!/usr/bin/env python
"""Native-NautilusTrader replication runner for report pairs (Blackbird proxy).

Runs the repo's native WFA strategy (``src.strategies.WFABacktestStrategy``)
inside NautilusTrader's own ``BacktestEngine`` -- no custom backtest engine.
A thin subclass, defined here, only changes *when* the native orders are
submitted (it does not change estimation, signals, sizing, fees or accounting).

Protocol (rebuilt from the prior zs_zw_report_replication_20261103 /
gc_gc2_report_replication_20261102 artifacts, whose scripts are not in the repo)
------------------------------------------------------------------------------
* Inputs: ``<prices-dir>/<SYMBOL>.csv`` read with the repo loader
  (``read_price_df``), aligned on common dates (``align_pair``).  Optional
  exclusion of Saturday/Sunday rows (no merging, no forward fill).
* Window: ``warmup_observations`` paired observations before
  ``evaluation_start`` + every paired observation in
  [``evaluation_start``, ``evaluation_end``].  With in_sample=200 and
  warmup=199, the native estimator's first 200-bar fit includes the first
  evaluation observation (native current-completed-bar inclusion), then refits
  every ``out_of_sample`` observations (native in-position deferral kept).
* Publication: source date D is stamped at D + ``publication_lag_days``
  00:00 UTC (bars are completed daily closes; nothing is known before then).
* Synchronisation: the strategy acts only when *both* legs' bars with the same
  timestamp have been delivered (no stale second leg).
* Execution: at a signal on source date D, native quantities are frozen and
  the orders are submitted at the next paired observation, after both books
  have updated, so NautilusTrader fills them at that next close.
  (Config ``fill_timing``/``--fill-timing``: ``d1`` = this default;
  ``same_bar`` = OPTIMISTIC sensitivity, fill at the signal bar's own close,
  which generated the signal -- possible look-ahead.)  Fills, fees
  and accounting are entirely NautilusTrader's (PerContractFeeModel).
* End of sample: intents still unsubmitted at the last observation expire
  (recorded); no forced terminal exit.  Open positions are marked to the
  final close.
* Equity: one row per evaluation source date = native account cash balance
  after that date's fills + native ``Position.unrealized_pnl`` at that date's
  closes.

Outputs (per pair in ``<out-dir>/<PAIR>/`` and aggregated at ``<out-dir>/``)
---------------------------------------------------------------------------
summary.json, manifest.json, trades.csv (completed spread trades from native
positions), signal_trades.csv (repo ``extract_trades``), signals.csv,
daily_equity.csv, fills.csv (every native OrderFilled event), nt_fills.csv,
nt_positions.csv, nt_account.csv, estimation_audit.csv, sizing_audit.csv,
unsubmitted_intents.csv.

Usage
-----
    python scripts/replicate_pairs.py --prices-dir data/tmp/zs_zw \
        --config src/config/replication/zs_zw_smoke_20261103.json \
        --out-dir data/tmp/zs_zw_smoke_out

Never connects to a broker; never downloads data.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import logging
import math
import os
import platform
import subprocess
import sys
from typing import Any

import numpy as np
import pandas as pd

_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

import nautilus_trader  # noqa: E402
from nautilus_trader.model.currencies import USD  # noqa: E402
from nautilus_trader.model.data import Bar  # noqa: E402
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide  # noqa: E402
from nautilus_trader.model.events import OrderFilled  # noqa: E402
from nautilus_trader.model.identifiers import Venue  # noqa: E402
from nautilus_trader.model.objects import Money, Price  # noqa: E402

from src.engine.data.loader import VENUE_NAME, align_pair, read_price_df  # noqa: E402
from src.engine.backtest.single_lag_runner import (  # noqa: E402
    configure_venue_fee_model,
    create_backtest_engine,
    create_instruments_and_bars,
)
from src.engine.backtest.trade_extractor import extract_trades, extract_trades_from_fills  # noqa: E402
from src.analysis.metrics import compute_metrics, trade_stats  # noqa: E402
from src.strategies import WFABacktestStrategy, WFAStrategyConfig  # noqa: E402

log = logging.getLogger("replicate_pairs")

NS_PER_DAY = 86_400 * 1_000_000_000
# "d1" (default): signal on source date D, orders filled at the next paired close.
# "same_bar" (OPTIMISTIC, possible look-ahead): filled at the close of the signal
#   bar itself, i.e. the same close that produced the z-score.  Sensitivity only.
FILL_TIMINGS = ("d1", "same_bar")
# "synchronized" (default): ReplicationStrategy below (T2).  "native_unsync"
#   (T7 diagnostic): NativeUnsyncStrategy, native callback timing, own calendars.
RUNNER_MODES = ("synchronized", "native_unsync")
TRADING_DAYS = 252


# ═══════════════════════════════════════════════ synchronized native strategy ══

class ReplicationStrategy(WFABacktestStrategy):
    """Native WFA strategy with synchronized pairing and next-close submission.

    Only the timing of order submission is changed.  The decision logic
    (``_process_wfa_bar`` / ``_execute_signal`` / ``_estimate``), sizing
    (``dollar_neutral_qty``) and order construction (``_submit_market``)
    are the repo's native code.
    """

    def __init__(self, config: WFAStrategyConfig, lag_ns: int,
                 eval_start: _dt.date, fill_timing: str = "d1") -> None:
        super().__init__(config)
        if fill_timing not in FILL_TIMINGS:
            raise ValueError(f"fill_timing must be one of {FILL_TIMINGS}, got {fill_timing!r}")
        self._lag_ns = int(lag_ns)
        self._fill_timing = fill_timing
        self._eval_start = eval_start
        self._last_bar: dict = {}
        self._processed_ts: int | None = None
        self._pending: list[dict] = []
        self._prev_obs: dict | None = None
        self._cur_date: _dt.date | None = None
        self._cur_ts: int | None = None
        # audit records
        self.equity_rows: list[dict] = []
        self.fill_rows: list[dict] = []
        self.sizing_rows: list[dict] = []
        self.estimation_rows: list[dict] = []
        self.submission_rows: list[dict] = []
        self.unsubmitted: list[dict] = []
        self.paired_callbacks = 0
        self.nav_fallbacks = 0
        self.rec_entry_caps: list[dict] = []
        # {date: (volume_a, volume_b)}; only used when max_volume_participation > 0
        self.daily_volumes: dict = {}

    def _entry_daily_volumes(self, date_val):
        return self.daily_volumes.get(date_val, (None, None))

    # ── data handling ──────────────────────────────────────────────────────
    def on_bar(self, bar: Bar) -> None:  # noqa: D401 - NautilusTrader hook
        iid = bar.bar_type.instrument_id
        if iid not in (self._iid_a, self._iid_b):
            return
        self._last_bar[iid] = bar
        bar_a = self._last_bar.get(self._iid_a)
        bar_b = self._last_bar.get(self._iid_b)
        if bar_a is None or bar_b is None:
            return
        if bar_a.ts_event != bar_b.ts_event or bar_a.ts_event == self._processed_ts:
            return
        self._processed_ts = bar_a.ts_event
        self._on_pair(bar_a.ts_event, float(bar_a.close), float(bar_b.close))

    def _on_pair(self, ts: int, price_a: float, price_b: float) -> None:
        self.paired_callbacks += 1
        source_date = pd.Timestamp(ts - self._lag_ns, unit="ns", tz="UTC").date()

        # 1. Previous observation's fills are processed: snapshot its equity.
        if self._prev_obs is not None:
            self._snapshot(self._prev_obs)

        # 2. Submit intents frozen at the previous paired signal.
        self._flush_pending(ts, source_date)

        # 3. Native decision on the completed pair.
        self._cur_date, self._cur_ts = source_date, ts
        if price_a > 0.0 and price_b > 0.0:
            self._process_wfa_bar(price_a, price_b, source_date)
        # 3b. OPTIMISTIC same_bar timing: submit now, so NautilusTrader fills
        #     at the close that generated the signal (possible look-ahead).
        if self._fill_timing == "same_bar":
            self._flush_pending(ts, source_date)
        self._prev_obs = {"ts": ts, "date": source_date,
                          "close_a": price_a, "close_b": price_b}

    def _flush_pending(self, ts: int, source_date: _dt.date) -> None:
        for intent in self._pending:
            self._submit_market(intent["instrument_id"], intent["side"], intent["qty"])
            self.submission_rows.append({
                **_intent_row(intent),
                "submitted_ts": ts,
                "submitted_source_date": str(source_date),
            })
        self._pending.clear()

    # ── execution hooks: freeze intents instead of submitting ─────────────
    def _do_enter_tranche(self, direction, qty_a, qty_b, date_val, z,
                          price_a, price_b) -> None:
        side_a = OrderSide.BUY if direction > 0 else OrderSide.SELL
        side_b = OrderSide.SELL if direction > 0 else OrderSide.BUY
        self._queue(self._iid_a, side_a, qty_a, "entry", date_val, z)
        self._queue(self._iid_b, side_b, qty_b, "entry", date_val, z)
        nav = self._get_nav()
        sigma, beta = self._is_sigma, self._is_beta
        stop_dist = self.config.stop_loss_z - self.config.entry_z
        self.sizing_rows.append({
            "signal_date": str(date_val), "signal_ts": self._cur_ts,
            "direction": direction, "z": z, "nav_usd": nav,
            "sigma": sigma, "beta": beta, "price_a": price_a, "price_b": price_b,
            "mult_a": self.config.mult_a, "mult_b": self.config.mult_b,
            "qty_a": qty_a, "qty_b": qty_b,
            "notional_a": qty_a * price_a * self.config.mult_a,
            "notional_b": qty_b * price_b * self.config.mult_b,
            "target_risk_usd": nav * self.config.risk_pct,
            "uncapped_notional_a": nav * self.config.risk_pct / (stop_dist * sigma)
            if sigma else float("nan"),
        })

    def _do_exit_all(self, price_a, price_b, date_val, z, reason) -> None:
        if abs(self._net_qty_a) > 1e-10:
            side = OrderSide.SELL if self._net_qty_a > 0.0 else OrderSide.BUY
            self._queue(self._iid_a, side, abs(self._net_qty_a), reason, date_val, z)
        if abs(self._net_qty_b) > 1e-10:
            side = OrderSide.SELL if self._net_qty_b > 0.0 else OrderSide.BUY
            self._queue(self._iid_b, side, abs(self._net_qty_b), reason, date_val, z)

    def _queue(self, iid, side, qty, reason, date_val, z) -> None:
        self._pending.append({
            "instrument_id": iid, "side": side, "qty": float(qty),
            "reason": reason, "signal_date": str(date_val),
            "signal_ts": self._cur_ts, "z": z,
        })

    def _get_nav(self) -> float:
        nav = super()._get_nav()
        if nav == self.config.initial_cash and self.cache.positions_open(strategy_id=self.id):
            # super() silently falls back to initial_cash on exceptions
            self.nav_fallbacks += 1
        return nav

    def _on_estimate_updated(self) -> None:
        n = self._current_n
        self.estimation_rows.append({
            "date": str(self._cur_date), "bar_number": n,
            "observations": self.config.in_sample,
            "johansen_ok": self._johansen_ok,
            "beta": self._is_beta, "mu": self._is_mu, "sigma": self._is_sigma,
            "in_position_at_boundary": bool(self._tranches),
        })

    def on_stop(self) -> None:
        # Native on_stop would force an end_of_backtest exit; the protocol
        # instead expires unsubmitted intents and marks open positions.
        self.unsubmitted = [_intent_row(i) for i in self._pending]
        self._pending.clear()

    def on_order_filled(self, event: OrderFilled) -> None:
        self.fill_rows.append({
            "ts_event": event.ts_event,
            "fill_time": str(pd.Timestamp(event.ts_event, unit="ns", tz="UTC")),
            "source_date": str(pd.Timestamp(event.ts_event - self._lag_ns,
                                            unit="ns", tz="UTC").date()),
            "instrument_id": str(event.instrument_id),
            "client_order_id": str(event.client_order_id),
            "side": "BUY" if event.is_buy else "SELL",
            "last_qty": float(event.last_qty),
            "last_px": float(event.last_px),
            "commission": float(event.commission.as_double()),
            "commission_ccy": str(event.commission.currency),
        })

    # ── equity snapshot ────────────────────────────────────────────────────
    def _snapshot(self, obs: dict) -> None:
        if obs["date"] < self._eval_start:
            return
        closes = {self._iid_a: obs["close_a"], self._iid_b: obs["close_b"]}
        account = self.portfolio.account(Venue(VENUE_NAME))
        cash = float(account.balance_total(USD).as_double())
        upnl, gross, legs = 0.0, 0.0, {}
        for pos in self.cache.positions_open(strategy_id=self.id):
            inst = self.cache.instrument(pos.instrument_id)
            px = closes[pos.instrument_id]
            upnl += float(pos.unrealized_pnl(Price(px, inst.price_precision)).as_double())
            gross += abs(float(pos.signed_qty)) * px * float(inst.multiplier)
            legs[str(pos.instrument_id)] = float(pos.signed_qty)
        equity = cash + upnl
        self.equity_rows.append({
            "date": str(obs["date"]),
            "available_at": str(pd.Timestamp(obs["ts"], unit="ns", tz="UTC").date()),
            "cash": cash, "unrealized_pnl": upnl, "equity": equity,
            "gross_notional": gross,
            "gross_leverage": gross / equity if equity else float("nan"),
            "qty_a": legs.get(str(self._iid_a), 0.0),
            "qty_b": legs.get(str(self._iid_b), 0.0),
        })

    def finalize(self) -> None:
        """Call after engine.run(): snapshot the last observation."""
        if self._prev_obs is not None:
            self._snapshot(self._prev_obs)


# ═════════════════════════════════════ native, unsynchronized (T7 diagnostic) ══

class NativeUnsyncStrategy(WFABacktestStrategy):
    """Native ``WFABacktestStrategy`` callback/timing, with logging only.

    Decision timing is the repo's own ``LifecycleMixin.on_bar``: only a leg-A
    bar triggers processing, and leg B is whatever ``cache.bar(B)`` holds at
    that moment (no equal-timestamp check; audit A04).  Orders are submitted
    immediately inside that callback (native ``_submit_market``) and filled by
    NautilusTrader against each instrument's current book, so a stale leg B is
    also *filled* at its stale price.  The only overrides are:

    * ``on_bar``: record both legs' timestamps, then call the native handler;
      snapshot equity once all bars of a timestamp have been delivered.
    * ``_do_enter_tranche`` / ``on_order_filled`` / ``_on_estimate_updated``:
      audit logging, then the native behaviour.
    * ``on_stop``: no forced ``end_of_backtest`` exit (same end-of-sample
      protocol as the synchronized runner: open positions are marked).
    """

    def __init__(self, config: WFAStrategyConfig, lag_ns: int, eval_start: _dt.date,
                 b_ts: list[int]) -> None:
        super().__init__(config)
        self._lag_ns = int(lag_ns)
        self._eval_start = eval_start
        self._b_ts = np.asarray(sorted(b_ts), dtype=np.int64)
        self._last_close: dict = {}
        self._snap_ts: int | None = None
        self.decision_rows: list[dict] = []
        self.equity_rows: list[dict] = []
        self.fill_rows: list[dict] = []
        self.sizing_rows: list[dict] = []
        self.estimation_rows: list[dict] = []
        self.unsubmitted: list[dict] = []
        self.paired_callbacks = 0
        self.nav_fallbacks = 0
        self._cur_ts: int | None = None
        self._cur_date: _dt.date | None = None

    def _src(self, ts: int) -> _dt.date:
        return pd.Timestamp(ts - self._lag_ns, unit="ns", tz="UTC").date()

    def on_bar(self, bar: Bar) -> None:  # noqa: D401 - NautilusTrader hook
        iid = bar.bar_type.instrument_id
        if iid not in (self._iid_a, self._iid_b):
            return
        ts = int(bar.ts_event)
        if self._snap_ts is not None and ts > self._snap_ts:
            self._snapshot(self._snap_ts)
            self._snap_ts = None
        self._last_close[iid] = float(bar.close)
        if bar.bar_type != self._bar_type_a:
            return
        cached_b = self.cache.bar(self._bar_type_b)
        row = {"ts_a": ts, "source_date_a": str(self._src(ts)), "close_a": float(bar.close)}
        if cached_b is None:
            row.update({"ts_b": None, "decision": False})
            self.decision_rows.append(row)
            return
        ts_b = int(cached_b.ts_event)
        # B bars in (ts_b, ts_a]: >0 means B has a bar for this (or an earlier
        # later-than-cached) timestamp that has not been delivered yet.
        b_behind = int(np.searchsorted(self._b_ts, ts, "right") - np.searchsorted(self._b_ts, ts_b, "right"))
        n_sig = len(self.rec_signals)
        flat_before = not self._tranches
        self._cur_ts, self._cur_date = ts, self._src(ts)
        self.paired_callbacks += 1
        super().on_bar(bar)  # native decision (LifecycleMixin.on_bar)
        new = self.rec_signals[n_sig:]
        row.update({
            "ts_b": ts_b, "source_date_b": str(self._src(ts_b)), "close_b_used": float(cached_b.close),
            "decision": True,
            "mismatch": ts_b != ts,
            "stale_b_age_days": (ts - ts_b) / NS_PER_DAY,
            "stale_b_bars_behind": b_behind,
            "b_has_bar_at_ts_a": bool(np.isin(ts, self._b_ts)),
            "bar_number": len(self._prices_a),
            "z": self.rec_zscores[-1] if self.rec_zscores else float("nan"),
            "beta": self._is_beta,
            "flat_before": flat_before,
            "actions": ";".join(str(s["action"]) for s in new),
        })
        self.decision_rows.append(row)
        self._snap_ts = ts  # _snapshot() skips pre-evaluation dates

    def _do_enter_tranche(self, direction, qty_a, qty_b, date_val, z, price_a, price_b) -> None:
        nav = self._get_nav()
        self.sizing_rows.append({
            "signal_ts": self._cur_ts, "signal_source_date": str(self._cur_date),
            "direction": direction, "z": z, "nav_usd": nav,
            "sigma": self._is_sigma, "beta": self._is_beta,
            "price_a": price_a, "price_b": price_b, "qty_a": qty_a, "qty_b": qty_b,
        })
        super()._do_enter_tranche(direction, qty_a, qty_b, date_val, z, price_a, price_b)

    def _on_estimate_updated(self) -> None:
        self.estimation_rows.append({
            "date": str(self._cur_date), "bar_number": self._current_n,
            "observations": self.config.in_sample, "johansen_ok": self._johansen_ok,
            "beta": self._is_beta, "mu": self._is_mu, "sigma": self._is_sigma,
            "in_position_at_boundary": bool(self._tranches),
        })

    def on_stop(self) -> None:
        # No forced end_of_backtest exit; open positions are marked (as in the
        # synchronized protocol).  Native submission is immediate, so nothing
        # is ever left unsubmitted.
        self.unsubmitted = []

    def on_order_filled(self, event: OrderFilled) -> None:
        self.fill_rows.append({
            "ts_event": event.ts_event,
            "fill_time": str(pd.Timestamp(event.ts_event, unit="ns", tz="UTC")),
            "source_date": str(self._src(event.ts_event)),
            "instrument_id": str(event.instrument_id),
            "client_order_id": str(event.client_order_id),
            "side": "BUY" if event.is_buy else "SELL",
            "last_qty": float(event.last_qty),
            "last_px": float(event.last_px),
            "commission": float(event.commission.as_double()),
            "commission_ccy": str(event.commission.currency),
        })

    def _snapshot(self, ts: int) -> None:
        """Equity after every bar of timestamp ``ts`` has been delivered."""
        date = self._src(ts)
        if date < self._eval_start:
            return
        account = self.portfolio.account(Venue(VENUE_NAME))
        cash = float(account.balance_total(USD).as_double())
        upnl, gross, legs = 0.0, 0.0, {}
        for pos in self.cache.positions_open(strategy_id=self.id):
            inst = self.cache.instrument(pos.instrument_id)
            px = self._last_close[pos.instrument_id]
            upnl += float(pos.unrealized_pnl(Price(px, inst.price_precision)).as_double())
            gross += abs(float(pos.signed_qty)) * px * float(inst.multiplier)
            legs[str(pos.instrument_id)] = float(pos.signed_qty)
        equity = cash + upnl
        self.equity_rows.append({
            "date": str(date),
            "available_at": str(pd.Timestamp(ts, unit="ns", tz="UTC").date()),
            "cash": cash, "unrealized_pnl": upnl, "equity": equity,
            "gross_notional": gross,
            "gross_leverage": gross / equity if equity else float("nan"),
            "qty_a": legs.get(str(self._iid_a), 0.0),
            "qty_b": legs.get(str(self._iid_b), 0.0),
        })

    def finalize(self) -> None:
        if self._snap_ts is not None:
            self._snapshot(self._snap_ts)
            self._snap_ts = None


def _intent_row(intent: dict) -> dict:
    return {
        "instrument_id": str(intent["instrument_id"]),
        "side": "BUY" if intent["side"] == OrderSide.BUY else "SELL",
        "qty": intent["qty"], "reason": intent["reason"],
        "signal_date": intent["signal_date"], "signal_ts": intent["signal_ts"],
        "z": intent["z"],
    }


# ═══════════════════════════════════════════════════════════════ helpers ══

def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_frame(df: pd.DataFrame) -> str:
    return hashlib.sha256(df.to_csv(float_format="%.10g").encode()).hexdigest()


def _git(*args: str) -> str | None:
    try:
        return subprocess.check_output(["git", *args], cwd=_PROJECT_ROOT,
                                       stderr=subprocess.DEVNULL, text=True).strip()
    except Exception:
        return None


def _jsonable(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        return float(obj) if math.isfinite(float(obj)) else None
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (pd.Timestamp, _dt.date)):
        return str(obj)
    return obj


def _write_json(path: str, obj: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_jsonable(obj), f, indent=2)
        f.write("\n")


def _stage_inputs(prices_dir: str, pair: dict, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    sym_a, sym_b = pair["assets"]
    eval_start = pd.Timestamp(cfg["evaluation_start"])
    eval_end = pd.Timestamp(cfg["evaluation_end"])
    warmup = int(cfg["warmup_observations"])

    details: dict = {}
    raw = {}
    for sym in (sym_a, sym_b):
        path = os.path.join(prices_dir, f"{sym}.csv")
        df = read_price_df(prices_dir, sym)
        raw[sym] = df
        details[sym] = {"source_path": os.path.relpath(path, _PROJECT_ROOT).replace("\\", "/")
                        if os.path.abspath(path).startswith(_PROJECT_ROOT) else path,
                        "source_sha256": _sha256(path), "source_rows": int(len(df))}

    df_a, df_b = align_pair(raw[sym_a], raw[sym_b])
    weekend_mask = df_a.index.dayofweek >= 5
    if cfg.get("drop_weekend_rows", True):
        df_a, df_b = df_a[~weekend_mask], df_b[~weekend_mask]

    in_eval = (df_a.index >= eval_start) & (df_a.index <= eval_end)
    pre = np.flatnonzero(df_a.index < eval_start)
    if len(pre) < warmup:
        raise SystemExit(f"{pair['name']}: only {len(pre)} pre-evaluation paired rows, need {warmup}")
    keep = np.zeros(len(df_a), dtype=bool)
    if warmup > 0:
        keep[pre[-warmup:]] = True
    keep |= in_eval
    df_a, df_b = df_a[keep], df_b[keep]
    n_eval = int(((df_a.index >= eval_start) & (df_a.index <= eval_end)).sum())
    if n_eval == 0:
        raise SystemExit(f"{pair['name']}: no evaluation rows")

    for sym, df in ((sym_a, df_a), (sym_b, df_b)):
        details[sym].update({
            "paired_rows_before_trim": int(len(align_pair(raw[sym_a], raw[sym_b])[0])),
            "weekend_rows_in_paired_source": int(weekend_mask.sum()),
            "weekend_rows_excluded": int(weekend_mask.sum()) if cfg.get("drop_weekend_rows", True) else 0,
            "staged_rows": int(len(df)),
            "staged_sha256": _sha256_frame(df),
            "warmup_rows": warmup,
            "warmup_start": str(df.index[0].date()) if warmup else None,
            "warmup_end": str(df.index[warmup - 1].date()) if warmup else None,
            "evaluation_rows": n_eval,
            "evaluation_start": str(df.index[warmup].date()),
            "evaluation_end": str(df.index[-1].date()),
        })
    return df_a, df_b, details


def _stage_inputs_unsync(prices_dir: str, pair: dict, cfg: dict) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """native_unsync staging: each leg keeps its OWN calendar (no intersection).

    Leg A (the native decision leg): ``warmup_observations`` own rows before
    ``evaluation_start`` + every own row in the evaluation window.  Leg B: every
    own row from its last row on/before leg A's first staged date (so the
    native ``cache.bar(B)`` is populated at A's first bar) to ``evaluation_end``.
    Weekend rows are dropped per leg when ``drop_weekend_rows``.
    """
    sym_a, sym_b = pair["assets"]
    eval_start = pd.Timestamp(cfg["evaluation_start"])
    eval_end = pd.Timestamp(cfg["evaluation_end"])
    warmup = int(cfg["warmup_observations"])
    details: dict = {}
    raw = {}
    for sym in (sym_a, sym_b):
        path = os.path.join(prices_dir, f"{sym}.csv")
        df = read_price_df(prices_dir, sym)
        wk = df.index.dayofweek >= 5
        if cfg.get("drop_weekend_rows", True):
            df = df[~wk]
        raw[sym] = df
        details[sym] = {"source_path": path, "source_sha256": _sha256(path),
                        "source_rows": int(len(wk)), "weekend_rows_excluded":
                        int(wk.sum()) if cfg.get("drop_weekend_rows", True) else 0}
    a = raw[sym_a]
    pre = np.flatnonzero(a.index < eval_start)
    if len(pre) < warmup:
        raise SystemExit(f"{pair['name']}: only {len(pre)} pre-evaluation leg-A rows, need {warmup}")
    start = a.index[pre[-warmup]] if warmup else eval_start
    df_a = a[(a.index >= start) & (a.index <= eval_end)]
    b = raw[sym_b]
    b_start = b.index[b.index <= start].max() if (b.index <= start).any() else b.index[0]
    df_b = b[(b.index >= b_start) & (b.index <= eval_end)]
    ia, ib = set(df_a.index), set(df_b.index)
    for sym, df in ((sym_a, df_a), (sym_b, df_b)):
        details[sym].update({"staged_rows": int(len(df)), "staged_sha256": _sha256_frame(df),
                             "staged_start": str(df.index[0].date()), "staged_end": str(df.index[-1].date()),
                             "evaluation_rows": int(((df.index >= eval_start) & (df.index <= eval_end)).sum())})
    details["calendar"] = {"dates_only_in_" + sym_a: sorted(str(d.date()) for d in ia - ib if d >= eval_start),
                           "dates_only_in_" + sym_b: sorted(str(d.date()) for d in ib - ia if d >= eval_start)}
    return df_a, df_b, details


def run_pair_native_unsync(pair: dict, cfg: dict, prices_dir: str, out_dir: str) -> dict:
    """T7: native WFABacktestStrategy timing, each leg on its own calendar."""
    params = cfg["params"]
    if cfg.get("ab_flags") or cfg.get("fill_timing", "d1") != "d1":
        raise SystemExit("native_unsync supports neither ab_flags nor fill_timing (native timing only)")
    name = pair["name"]
    sym_a, sym_b = pair["assets"]
    mult_a, mult_b = (float(m) for m in pair["multipliers"])
    initial_cash = float(cfg["initial_cash"])
    lag_ns = int(cfg.get("publication_lag_days", 1)) * NS_PER_DAY
    eval_start = pd.Timestamp(cfg["evaluation_start"]).date()
    os.makedirs(out_dir, exist_ok=True)

    df_a, df_b, input_details = _stage_inputs_unsync(prices_dir, pair, cfg)
    shift = pd.Timedelta(days=int(cfg.get("publication_lag_days", 1)))
    sh_a, sh_b = df_a.copy(), df_b.copy()
    sh_a.index = sh_a.index + shift
    sh_b.index = sh_b.index + shift
    fee, slippage = float(params.get("fee", 0.0)), float(params.get("slippage", 0.0))
    venue_fee_model, instr_fee = configure_venue_fee_model(name, True, fee, slippage, initial_cash)
    instr_a, instr_b, bars_a, bars_b, iid_a, iid_b = create_instruments_and_bars(
        sym_a, sym_b, mult_a, mult_b, sh_a, sh_b, True, 0, instr_fee)
    engine = create_backtest_engine(name)
    engine.add_venue(venue=Venue(VENUE_NAME), oms_type=OmsType.NETTING,
                     account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(initial_cash, USD)], fee_model=venue_fee_model)
    engine.add_instrument(instr_a)
    engine.add_instrument(instr_b)
    engine.add_data(bars_a)
    engine.add_data(bars_b)
    scfg = WFAStrategyConfig(
        order_id_tag="000", instrument_id_a=iid_a, instrument_id_b=iid_b,
        mult_a=mult_a, mult_b=mult_b,
        in_sample=int(params["in_sample"]), out_of_sample=int(params["out_of_sample"]),
        entry_z=float(params["entry_z"]), exit_z=float(params["exit_z"]),
        stop_loss_z=float(params["stop_loss_z"]), risk_pct=float(params["risk_pct"]),
        initial_cash=initial_cash, johansen_filter=bool(params["johansen_filter"]),
        johansen_cv=int(params["johansen_cv"]), integer_qty=True,
        max_holding_period_days=int(params["max_holding_period_days"]),
        halflife_filter_enabled=bool(params["halflife_filter_enabled"]),
        rolling_window_days=int(params["rolling_window_days"]),
        max_halflife_days=int(params["max_halflife_days"]),
    )
    strat = NativeUnsyncStrategy(scfg, lag_ns=lag_ns, eval_start=eval_start,
                                 b_ts=[int(b.ts_event) for b in bars_b])
    engine.add_strategy(strat)
    log.info("%s: native_unsync on %d %s rows / %d %s rows", name, len(df_a), sym_a, len(df_b), sym_b)
    engine.run()
    strat.finalize()

    nt_pos = engine.trader.generate_positions_report()
    nt_fills = engine.trader.generate_order_fills_report()
    nt_acct = engine.trader.generate_account_report(Venue(VENUE_NAME))
    for df, fn in ((nt_pos, "nt_positions.csv"), (nt_fills, "nt_fills.csv"), (nt_acct, "nt_account.csv")):
        (df if df is not None else pd.DataFrame()).to_csv(os.path.join(out_dir, fn))
    open_positions_end = len(engine.cache.positions_open())
    engine.dispose()

    eq_df = pd.DataFrame(strat.equity_rows)
    eq_df.to_csv(os.path.join(out_dir, "daily_equity.csv"), index=False)
    fills_df = pd.DataFrame(strat.fill_rows)
    # Stale-fill audit: compare each fill with that leg's own close for the fill's source date.
    closes = {str(iid_a): {str(d.date()): float(c) for d, c in df_a["Close"].items()},
              str(iid_b): {str(d.date()): float(c) for d, c in df_b["Close"].items()}}
    if not fills_df.empty:
        fills_df["own_close_on_source_date"] = [closes[i].get(d) for i, d in
                                                zip(fills_df["instrument_id"], fills_df["source_date"])]
    fills_df.to_csv(os.path.join(out_dir, "fills.csv"), index=False)
    dec = pd.DataFrame(strat.decision_rows)
    dec.to_csv(os.path.join(out_dir, "decisions.csv"), index=False)
    pd.DataFrame(strat.sizing_rows).to_csv(os.path.join(out_dir, "sizing_audit.csv"), index=False)
    pd.DataFrame(strat.estimation_rows).to_csv(os.path.join(out_dir, "estimation_audit.csv"), index=False)
    sig_df = pd.DataFrame(strat.rec_signals)
    sig_df.to_csv(os.path.join(out_dir, "signals.csv"), index=False)
    trades = _completed_trades(nt_pos)
    trades.to_csv(os.path.join(out_dir, "trades.csv"), index=False)

    equity = pd.Series(eq_df["equity"].values, index=pd.to_datetime(eq_df["date"]), name="equity")
    m = _metrics(equity)
    d = dec[dec["decision"]] if len(dec) else dec
    d_eval = d[pd.to_datetime(d["source_date_a"]).dt.date >= eval_start] if len(d) else d
    n_completed = int(len(trades))
    n_win = int((trades["net_pnl"] > 0).sum()) if n_completed else 0

    def _mm(frame: pd.DataFrame) -> dict:
        mm = frame[frame["mismatch"]]
        return {"decisions": int(len(frame)), "mismatched": int(len(mm)),
                "mismatched_b_bar_pending": int((mm["stale_b_bars_behind"] > 0).sum()),
                "mismatched_b_no_bar_at_ts": int((mm["b_has_bar_at_ts_a"] == False).sum()),  # noqa: E712
                "stale_b_age_days_counts": {str(k): int(v) for k, v in
                                            mm["stale_b_age_days"].value_counts().sort_index().items()},
                "stale_b_bars_behind_counts": {str(k): int(v) for k, v in
                                               mm["stale_b_bars_behind"].value_counts().sort_index().items()}}

    summary = {
        "pair": name, "assets": [sym_a, sym_b], "multipliers": [mult_a, mult_b],
        "runner_mode": "native_unsync",
        "runner_mode_note": "native LifecycleMixin.on_bar: leg A bar triggers; cached leg B used with no "
                            "equal-timestamp check; native immediate submission; legs on own calendars",
        "total_return": m["total_return"], "cagr": m["cagr"], "max_drawdown": m["max_drawdown"],
        "max_drawdown_date": m["max_drawdown_date"], "sharpe": m["sharpe"], "ann_vol": m["ann_vol"],
        "completed_spread_trades": n_completed, "winning_trades": n_win,
        "win_rate": (n_win / n_completed) if n_completed else None,
        "entry_signals": int((sig_df["action"].isin(["long_spread", "short_spread"])).sum()) if len(sig_df) else 0,
        "exit_signals_by_reason": sig_df[~sig_df["action"].isin(["long_spread", "short_spread"])]["action"]
        .value_counts().to_dict() if len(sig_df) else {},
        "commissions_usd": float(fills_df["commission"].sum()) if len(fills_df) else 0.0,
        "starting_equity": float(equity.iloc[0]), "final_equity": float(equity.iloc[-1]),
        "final_unrealized_pnl": float(eq_df["unrealized_pnl"].iloc[-1]),
        "open_native_positions_at_end": open_positions_end,
        "max_daily_gross_leverage": float(eq_df["gross_leverage"].max()) if len(eq_df) else None,
        "evaluation_start": str(equity.index[0].date()), "evaluation_end": str(equity.index[-1].date()),
        "evaluation_observations": int(len(equity)),
        "leg_a_callbacks_without_cached_b": int((~dec["decision"]).sum()) if len(dec) else 0,
        "timestamp_mismatch_all_decisions": _mm(d) if len(d) else {},
        "timestamp_mismatch_evaluation_decisions": _mm(d_eval) if len(d_eval) else {},
        "model_fits": len(strat.estimation_rows),
        "johansen_passing_fits": int(sum(r["johansen_ok"] for r in strat.estimation_rows)),
        "repo_compute_metrics": compute_metrics(equity),
    }
    _write_json(os.path.join(out_dir, "summary.json"), summary)
    return {"summary": summary, "input_details": input_details}


def _completed_trades(pos_df: pd.DataFrame) -> pd.DataFrame:
    cols = ["ts_opened", "ts_closed", "net_pnl", "legs", "instruments"]
    if pos_df is None or pos_df.empty or "ts_closed" not in pos_df.columns:
        return pd.DataFrame(columns=cols)
    df = pos_df.copy()
    df = df[df["ts_closed"].notna() & (df["ts_closed"].astype(str) != "")]
    if df.empty:
        return pd.DataFrame(columns=cols)
    df["pnl"] = df["realized_pnl"].astype(str).str.split().str[0].astype(float)
    out = (df.groupby(["ts_opened", "ts_closed"], as_index=False)
             .agg(net_pnl=("pnl", "sum"), legs=("pnl", "size"),
                  instruments=("instrument_id", lambda s: "/".join(map(str, s)))))
    out["net_pnl"] = out["net_pnl"].round(2)
    return out.sort_values("ts_opened").reset_index(drop=True)[cols]


def _metrics(equity: pd.Series) -> dict:
    """Repo definitions (src.analysis.metrics.compute_metrics), unrounded."""
    rets = equity.pct_change().dropna()
    total_return = float(equity.iloc[-1] / equity.iloc[0] - 1)
    n_years = len(rets) / TRADING_DAYS
    cagr = float(max(0.0, 1 + total_return) ** (1 / n_years) - 1) if n_years > 0 else 0.0
    sd = rets.std(ddof=1)
    sharpe = float(rets.mean() / sd * math.sqrt(TRADING_DAYS)) if sd > 0 else 0.0
    dd = equity / equity.expanding().max() - 1
    return {"total_return": total_return, "cagr": cagr, "sharpe": sharpe,
            "ann_vol": float(sd * math.sqrt(TRADING_DAYS)),
            "max_drawdown": float(dd.min()),
            "max_drawdown_date": str(dd.idxmin().date()) if len(dd) else None}


# ═══════════════════════════════════════════════════════════════ one pair ══

def run_pair(pair: dict, cfg: dict, prices_dir: str, out_dir: str) -> dict:
    params = cfg["params"]
    name = pair["name"]
    sym_a, sym_b = pair["assets"]
    mult_a, mult_b = (float(m) for m in pair["multipliers"])
    initial_cash = float(cfg["initial_cash"])
    lag_ns = int(cfg.get("publication_lag_days", 1)) * NS_PER_DAY
    eval_start = pd.Timestamp(cfg["evaluation_start"]).date()
    os.makedirs(out_dir, exist_ok=True)

    df_a, df_b, input_details = _stage_inputs(prices_dir, pair, cfg)
    shift = pd.Timedelta(days=int(cfg.get("publication_lag_days", 1)))
    sh_a, sh_b = df_a.copy(), df_b.copy()
    sh_a.index = sh_a.index + shift
    sh_b.index = sh_b.index + shift

    fee, slippage = float(params.get("fee", 0.0)), float(params.get("slippage", 0.0))
    # A/B audit flags; every default reproduces the original T2 behaviour.
    ab = dict(cfg.get("ab_flags", {}))
    apply_slip = bool(ab.get("apply_slippage_fee", False))
    max_lev = float(ab.get("max_gross_leverage", 0.0))
    max_part = float(ab.get("max_volume_participation", 0.0))
    if apply_slip:
        venue_fee_model, instr_fee = configure_venue_fee_model(
            name, True, fee, slippage, initial_cash, apply_futures_slippage=True)
    else:
        venue_fee_model, instr_fee = configure_venue_fee_model(name, True, fee, slippage, initial_cash)
    instr_a, instr_b, bars_a, bars_b, iid_a, iid_b = create_instruments_and_bars(
        sym_a, sym_b, mult_a, mult_b, sh_a, sh_b, True, 0, instr_fee)

    engine = create_backtest_engine(name)
    engine.add_venue(venue=Venue(VENUE_NAME), oms_type=OmsType.NETTING,
                     account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(initial_cash, USD)],
                     fee_model=venue_fee_model)
    engine.add_instrument(instr_a)
    engine.add_instrument(instr_b)
    engine.add_data(bars_a)
    engine.add_data(bars_b)

    scfg = WFAStrategyConfig(
        order_id_tag="000",
        instrument_id_a=iid_a, instrument_id_b=iid_b,
        mult_a=mult_a, mult_b=mult_b,
        in_sample=int(params["in_sample"]), out_of_sample=int(params["out_of_sample"]),
        entry_z=float(params["entry_z"]), exit_z=float(params["exit_z"]),
        stop_loss_z=float(params["stop_loss_z"]), risk_pct=float(params["risk_pct"]),
        initial_cash=initial_cash,
        johansen_filter=bool(params["johansen_filter"]),
        johansen_cv=int(params["johansen_cv"]),
        integer_qty=True,
        max_holding_period_days=int(params["max_holding_period_days"]),
        halflife_filter_enabled=bool(params["halflife_filter_enabled"]),
        rolling_window_days=int(params["rolling_window_days"]),
        max_halflife_days=int(params["max_halflife_days"]),
        **({"max_gross_leverage": max_lev} if max_lev > 0.0 else {}),
        **({"max_volume_participation": max_part} if max_part > 0.0 else {}),
    )
    fill_timing = cfg.get("fill_timing", "d1")
    strat = ReplicationStrategy(scfg, lag_ns=lag_ns, eval_start=eval_start,
                                fill_timing=fill_timing)
    volume_details = None
    if max_part > 0.0:
        vdir = ab.get("volume_dir") or prices_dir
        vols = {}
        volume_details = {}
        for sym in (sym_a, sym_b):
            vpath = os.path.join(vdir, f"{sym}_unadjusted.csv")
            vdf = pd.read_csv(vpath, usecols=["date", "volume"])
            vols[sym] = {pd.Timestamp(d).date(): float(v) for d, v in zip(vdf["date"], vdf["volume"])}
            volume_details[sym] = {"path": vpath, "sha256": _sha256(vpath)}
        strat.daily_volumes = {
            d.date(): (vols[sym_a].get(d.date()), vols[sym_b].get(d.date())) for d in df_a.index
        }
    engine.add_strategy(strat)

    log.info("%s: running native engine on %d paired observations", name, len(df_a))
    engine.run()
    strat.finalize()

    nt_pos = engine.trader.generate_positions_report()
    nt_fills = engine.trader.generate_order_fills_report()
    nt_acct = engine.trader.generate_account_report(Venue(VENUE_NAME))
    for df, fn in ((nt_pos, "nt_positions.csv"), (nt_fills, "nt_fills.csv"), (nt_acct, "nt_account.csv")):
        (df if df is not None else pd.DataFrame()).to_csv(os.path.join(out_dir, fn))
    open_positions_end = len(engine.cache.positions_open())
    engine.dispose()

    eq_df = pd.DataFrame(strat.equity_rows)
    eq_df.to_csv(os.path.join(out_dir, "daily_equity.csv"), index=False)
    fills_df = pd.DataFrame(strat.fill_rows)
    fills_df.to_csv(os.path.join(out_dir, "fills.csv"), index=False)
    pd.DataFrame(strat.submission_rows).to_csv(os.path.join(out_dir, "submissions.csv"), index=False)
    pd.DataFrame(strat.sizing_rows).to_csv(os.path.join(out_dir, "sizing_audit.csv"), index=False)
    pd.DataFrame(strat.estimation_rows).to_csv(os.path.join(out_dir, "estimation_audit.csv"), index=False)
    pd.DataFrame(strat.unsubmitted).to_csv(os.path.join(out_dir, "unsubmitted_intents.csv"), index=False)
    sig_df = pd.DataFrame(strat.rec_signals)
    sig_df.to_csv(os.path.join(out_dir, "signals.csv"), index=False)

    trades = _completed_trades(nt_pos)
    trades.to_csv(os.path.join(out_dir, "trades.csv"), index=False)
    if max_lev > 0.0 or max_part > 0.0:
        pd.DataFrame(strat.rec_entry_caps).to_csv(os.path.join(out_dir, "entry_caps.csv"), index=False)

    equity = pd.Series(eq_df["equity"].values, index=pd.to_datetime(eq_df["date"]), name="equity")
    sig_trades = extract_trades(strat.rec_signals, equity)
    sig_trades.to_csv(os.path.join(out_dir, "signal_trades.csv"), index=False)

    m = _metrics(equity)
    # Fill-price deviation from the published close of the fill observation.
    close_lookup = {
        (str(iid_a), str(d.date())): float(c) for d, c in df_a["Close"].items()
    } | {(str(iid_b), str(d.date())): float(c) for d, c in df_b["Close"].items()}
    dev_cost = 0.0
    contract_sides = 0.0
    commissions = 0.0
    if not fills_df.empty:
        mults = {str(iid_a): mult_a, str(iid_b): mult_b}
        for r in fills_df.itertuples():
            c = close_lookup.get((r.instrument_id, r.source_date))
            if c is not None:
                sgn = 1.0 if r.side == "BUY" else -1.0
                dev_cost += sgn * (r.last_px - c) * r.last_qty * mults[r.instrument_id]
        contract_sides = float(fills_df["last_qty"].sum())
        commissions = float(fills_df["commission"].sum())
    n_completed = int(len(trades))
    n_win = int((trades["net_pnl"] > 0).sum()) if n_completed else 0
    lev_idx = eq_df["gross_leverage"].idxmax() if len(eq_df) else None

    summary = {
        "pair": name, "assets": [sym_a, sym_b], "multipliers": [mult_a, mult_b],
        "total_return": m["total_return"],
        "cagr": m["cagr"],
        "cagr_definition": "repo compute_metrics: (1+TR)**(252/n_daily_returns)-1",
        "max_drawdown": m["max_drawdown"], "max_drawdown_date": m["max_drawdown_date"],
        "sharpe": m["sharpe"],
        "sharpe_definition": "repo compute_metrics: mean/std(ddof=1) of daily equity pct_change * sqrt(252), rf=0",
        "sharpe_annualization": TRADING_DAYS, "risk_free_rate": 0,
        "ann_vol": m["ann_vol"],
        "completed_spread_trades": n_completed,
        "winning_trades": n_win,
        "win_rate": (n_win / n_completed) if n_completed else None,
        "entry_signals": int((sig_df["action"].isin(["long_spread", "short_spread"])).sum()) if len(sig_df) else 0,
        "exit_signals_by_reason": sig_df[~sig_df["action"].isin(["long_spread", "short_spread"])]["action"]
        .value_counts().to_dict() if len(sig_df) else {},
        "commissions_usd": commissions,
        "fee_per_contract_side": float(params.get("fee", 0.0)),
        "total_contract_sides": contract_sides,
        "fill_vs_published_close_cost_usd": dev_cost,
        "configured_slippage": float(params.get("slippage", 0.0)),
        "configured_slippage_applied": False,
        "configured_slippage_note": "Native futures path uses PerContractFeeModel; the slippage value is only "
                                    "set as instrument taker/maker fee, which that fee model ignores.",
        "financing_usd": 0.0,
        "max_daily_gross_leverage": float(eq_df.loc[lev_idx, "gross_leverage"]) if lev_idx is not None else None,
        "max_daily_gross_leverage_date": str(eq_df.loc[lev_idx, "date"]) if lev_idx is not None else None,
        "starting_equity": float(equity.iloc[0]),
        "final_equity": float(equity.iloc[-1]),
        "final_cash": float(eq_df["cash"].iloc[-1]),
        "final_unrealized_pnl": float(eq_df["unrealized_pnl"].iloc[-1]),
        "open_native_positions_at_end": open_positions_end,
        "unsubmitted_end_intents": len(strat.unsubmitted),
        "evaluation_start": str(equity.index[0].date()),
        "evaluation_end": str(equity.index[-1].date()),
        "evaluation_observations": int(len(equity)),
        "warmup_observations": int(cfg["warmup_observations"]),
        "paired_callbacks": strat.paired_callbacks,
        "model_fits": len(strat.estimation_rows),
        "johansen_passing_fits": int(sum(r["johansen_ok"] for r in strat.estimation_rows)),
        "nav_fallbacks_detected": strat.nav_fallbacks,
        "repo_compute_metrics": compute_metrics(equity),
        "repo_trade_stats_signal_based": trade_stats(sig_trades),
    }
    if "fill_timing" in cfg:
        # Only recorded when set explicitly, so default outputs stay byte-identical.
        summary["fill_timing"] = fill_timing
        summary["fill_timing_note"] = (
            "OPTIMISTIC: same_bar fills at the close of the signal bar, i.e. the close that "
            "generated the signal (possible look-ahead); not executable as stated."
            if fill_timing == "same_bar" else
            "d1: close of source date D published at D+1; fill at the next paired close.")
    if ab:
        summary["ab_flags"] = ab
        summary["configured_slippage_applied"] = apply_slip
        if apply_slip:
            summary["configured_slippage_note"] = (
                "A07 flag on: PerContractPlusNotionalSlippageFeeModel charges fee/contract + "
                "slippage x fill notional (qty*px*multiplier) on every fill, booked as commission.")
            summary["slippage_usd"] = commissions - fee * contract_sides
            summary["per_contract_fees_usd"] = fee * contract_sides
    if bool(ab.get("trade_pnl_from_fills", False)):
        ft = extract_trades_from_fills(fills_df, {str(iid_a): mult_a, str(iid_b): mult_b})
        ft.to_csv(os.path.join(out_dir, "trades_from_fills.csv"), index=False)
        n_ft = int(len(ft))
        st = summary["repo_trade_stats_signal_based"]
        summary["a03_trade_pnl"] = {
            "fill_based_trades": n_ft,
            "fill_based_wins": int((ft["net_pnl"] > 0).sum()) if n_ft else 0,
            "fill_based_win_rate": float((ft["net_pnl"] > 0).mean()) if n_ft else None,
            "fill_based_net_pnl_sum": float(ft["net_pnl"].sum()) if n_ft else 0.0,
            "fill_based_net_pnl": [float(x) for x in ft["net_pnl"]],
            "equity_based_trades": st.get("n_trades"),
            "equity_based_win_rate": st.get("win_rate"),
            "equity_based_pnl": [float(x) for x in sig_trades["pnl"]] if len(sig_trades) else [],
            "native_position_win_rate": summary["win_rate"],
            "reconciliation_final_cash_minus_initial": float(eq_df["cash"].iloc[-1]) - initial_cash,
        }
    if max_lev > 0.0 or max_part > 0.0:
        summary["entry_caps"] = {
            "max_gross_leverage": max_lev, "max_volume_participation": max_part,
            "volume_source": volume_details,
            "volume_basis": "signal-date (source date D) volume of the held contract from <SYM>_unadjusted.csv; "
                            "fill is at the next paired close",
            "capped_entries": int(sum(1 for r in strat.rec_entry_caps if r["scale"] < 1.0 and not r["cancelled"])),
            "cancelled_entries": int(sum(1 for r in strat.rec_entry_caps if r["cancelled"])),
            "events": strat.rec_entry_caps,
        }
    _write_json(os.path.join(out_dir, "summary.json"), summary)
    return {"summary": summary, "input_details": input_details}


# ═══════════════════════════════════════════════════════════════════ main ══

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--prices-dir", required=True, help="Directory with <SYMBOL>.csv price files")
    ap.add_argument("--config", required=True, help="Replication config JSON")
    ap.add_argument("--out-dir", required=True, help="Output directory (created)")
    ap.add_argument("--fill-timing", choices=FILL_TIMINGS, default=None,
                    help="Override config 'fill_timing'. d1 (default): fill at the next paired close. "
                         "same_bar: OPTIMISTIC, fill at the signal bar's own close (possible look-ahead).")
    ap.add_argument("--runner-mode", choices=RUNNER_MODES, default=None,
                    help="Override config 'runner_mode'. synchronized (default): T2 paired callbacks, "
                         "common-date calendar, next-paired-close fills. native_unsync (T7 diagnostic): "
                         "native WFABacktestStrategy callback/timing, each leg on its own calendar.")
    ap.add_argument("--log-level", default="INFO")
    args = ap.parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level.upper()),
                        format="%(asctime)s %(levelname)-7s %(name)s %(message)s")
    # The repo's strategy modules log every re-estimate at INFO; keep them quieter.
    logging.getLogger("src").setLevel(logging.WARNING)

    with open(args.config, encoding="utf-8") as f:
        cfg = json.load(f)
    if args.fill_timing is not None:
        cfg["fill_timing"] = args.fill_timing
    if args.runner_mode is not None:
        cfg["runner_mode"] = args.runner_mode
    runner_mode = cfg.get("runner_mode", "synchronized")
    if runner_mode not in RUNNER_MODES:
        raise SystemExit(f"runner_mode must be one of {RUNNER_MODES}, got {runner_mode!r}")
    if runner_mode == "native_unsync":
        log.warning("runner_mode=native_unsync: DIAGNOSTIC. Native leg-A-triggered decisions with a "
                    "possibly stale cached leg B, each leg on its own calendar (audit A04).")
    if cfg.get("fill_timing", "d1") == "same_bar":
        log.warning("fill_timing=same_bar is OPTIMISTIC: fills at the close that generated the "
                    "signal (possible look-ahead). Use for sensitivity only.")
    os.makedirs(args.out_dir, exist_ok=True)
    started = _dt.datetime.now(_dt.timezone.utc).isoformat()

    results = {}
    inputs = {}
    for pair in cfg["pairs"]:
        runner = run_pair_native_unsync if runner_mode == "native_unsync" else run_pair
        res = runner(pair, cfg, args.prices_dir, os.path.join(args.out_dir, pair["name"]))
        results[pair["name"]] = res["summary"]
        inputs[pair["name"]] = res["input_details"]
        s = res["summary"]
        log.info("%s: TR=%.4f%% CAGR=%.4f%% MDD=%.4f%% Sharpe=%.4f trades=%d win=%s comm=%.2f maxlev=%.3f",
                 pair["name"], s["total_return"] * 100, s["cagr"] * 100, s["max_drawdown"] * 100,
                 s["sharpe"], s["completed_spread_trades"], s["win_rate"], s["commissions_usd"],
                 s["max_daily_gross_leverage"] or float("nan"))

    _write_json(os.path.join(args.out_dir, "summary.json"),
                {"config": os.path.basename(args.config), "pairs": results})
    manifest = {
        "native_engine_only": True,
        "custom_backtest_engine": False,
        "strategy": "scripts/replicate_pairs.py:" + ("NativeUnsyncStrategy" if runner_mode == "native_unsync"
                                                     else "ReplicationStrategy") + "(src.strategies.WFABacktestStrategy)",
        "broker_connected": False,
        "data_downloaded": False,
        "backtest_runs": len(cfg["pairs"]),
        "started_utc": started,
        "finished_utc": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "command": [sys.executable, *sys.argv],
        "cwd": os.getcwd(),
        "config_path": args.config,
        "config_sha256": _sha256(args.config),
        "config": cfg,
        "params": cfg["params"],
        "prices_dir": args.prices_dir,
        "input_details": inputs,
        "nautilus_trader_version": nautilus_trader.__version__,
        "python_version": platform.python_version(),
        "pandas_version": pd.__version__,
        "numpy_version": np.__version__,
        "platform": platform.platform(),
        "git_commit": _git("rev-parse", "HEAD"),
        "git_branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain")),
        "runner_sha256": _sha256(os.path.abspath(__file__)),
    }
    _write_json(os.path.join(args.out_dir, "manifest.json"), manifest)
    log.info("Outputs written to %s", args.out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
