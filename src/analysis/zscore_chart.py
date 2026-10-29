"""Z-score chart helpers for live trading.

Two responsibilities
--------------------
1. **Gap backfill** — when live_multi restarts after an absence of N days,
   ``backfill_gap_bars`` recomputes z-scores for the missing calendar days
   using the already-downloaded continuous series and appends rows to the
   monitor_{sid}.csv so the Streamlit dashboard shows a continuous chart.

2. **JSON sidecar writer** — ``write_zscore_json`` serialises the monitor CSV
   + signal markers into a compact JSON file (``zscore_{sid}.json``) that the
   Streamlit dashboard can consume without querying SQLite at every refresh.
   ``make_chart_renderer`` returns a zero-arg callable suitable for wiring
   into ``strategy._chart_renderer``.

Both functions are safe to call from async and threaded contexts — they only
do file I/O and never touch the exchange or the strategy object's internal
state.
"""
from __future__ import annotations

import json
import logging
import math
import os
from datetime import date, datetime, timezone
from typing import Callable, Optional, TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    from src.strategies.live.base.strategy import WFALiveStrategyBase
    from src.storage.state_store import StateStore

log = logging.getLogger(__name__)

MONITOR_COLUMNS = [
    "timestamp", "price_a", "price_b", "beta", "mu", "sigma", "zscore",
    "in_position", "cooldown", "next_reestimate_bar", "halflife_days",
]

# ── internal helpers ──────────────────────────────────────────────────────────

def _monitor_path(strategy_id: str, monitor_dir: str) -> str:
    return os.path.join(monitor_dir, f"monitor_{strategy_id}.csv")


def _json_path(strategy_id: str, monitor_dir: str) -> str:
    return os.path.join(monitor_dir, f"zscore_{strategy_id}.json")


def _read_monitor(path: str) -> pd.DataFrame:
    if not os.path.isfile(path):
        return pd.DataFrame()
    try:
        df = pd.read_csv(path, header=None, names=MONITOR_COLUMNS, skiprows=1)
        if "timestamp" in df.columns:
            df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
        return df
    except Exception:
        log.exception("Failed to read monitor CSV: %s", path)
        return pd.DataFrame()


def _last_valid_zscore_date(path: str) -> Optional[date]:
    """Return the latest date that has a non-NaN z-score in the monitor CSV.

    Only rows with a valid zscore column are considered — rows written during
    the in-sample accumulation phase (before estimation is ready) have empty
    zscore and must not block backfill.
    """
    df = _read_monitor(path)
    if df.empty or "timestamp" not in df.columns or "zscore" not in df.columns:
        return None
    valid = df.dropna(subset=["zscore"])
    if valid.empty:
        return None
    ts = valid["timestamp"].dropna()
    if ts.empty:
        return None
    return ts.max().date()


def _normalize_price_df(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise a price DataFrame to a DatetimeIndex with a 'Close' column.

    Handles the two common shapes produced by the continuous-series builder:
    * DatetimeIndex + lowercase 'close' column  (IB stitcher output)
    * Integer index  + 'date' column  (some CSV readers)
    """
    df = df.copy()
    # Move 'date' column into index if it exists as a column
    if "date" in df.columns:
        df = df.set_index("date")
    df.index = pd.to_datetime(df.index).normalize()
    df = df.sort_index()
    # Standardise column name to 'Close'
    col_map = {c: "Close" for c in df.columns if c.lower() == "close"}
    if col_map:
        df = df.rename(columns=col_map)
    elif "Close" not in df.columns:
        # Last resort: capitalise all columns
        df.columns = [c.capitalize() for c in df.columns]
    return df[["Close"]].dropna()


# ── public API ────────────────────────────────────────────────────────────────

def backfill_gap_bars(
    strategy:    "WFALiveStrategyBase",
    df_a:        pd.DataFrame,
    df_b:        pd.DataFrame,
    monitor_dir: str,
    max_bars:    Optional[int] = None,
    max_date:    Optional[date] = None,
) -> int:
    """Append missing bars to monitor_{sid}.csv for calendar gap days.

    Computes z-score for each day in ``df_a ∩ df_b`` that is newer than the
    last valid-zscore row already in the CSV, using the strategy's current β/μ/σ.

    Parameters
    ----------
    strategy:
        A warmed-up live strategy (β/μ/σ must be set).
    df_a, df_b:
        Price DataFrames from the continuous-series builder.  May have a
        ``'date'`` column or a DatetimeIndex, and lowercase ``'close'``.
    monitor_dir:
        Directory that holds ``monitor_{sid}.csv``.
    max_bars:
        Cap on bars to write.  Defaults to ``strategy.config.in_sample``.
    max_date:
        Inclusive upper bound on dates to write.  Pass
        ``strategy._last_processed_date`` to exclude the last seed bar
        (``common[-1]``) which will be processed by the strategy on the
        first live poll — prevents duplicate rows.

    Returns
    -------
    int
        Number of rows appended (0 if nothing to fill).
    """
    sid = strategy._sid
    path = _monitor_path(sid, monitor_dir)
    last_date = _last_valid_zscore_date(path)

    beta  = getattr(strategy, "_is_beta",  None)
    mu    = getattr(strategy, "_is_mu",    None)
    sigma = getattr(strategy, "_is_sigma", None)
    halflife = getattr(strategy, "_current_halflife", None)
    halflife_text = (
        ""
        if halflife is None or (isinstance(halflife, float) and halflife != halflife)
        else str(halflife)
    )

    if beta is None or sigma is None or sigma == 0.0:
        log.debug("[%s] backfill_gap_bars: no estimation params yet, skipping.", sid)
        return 0

    if max_bars is None:
        max_bars = getattr(getattr(strategy, "config", None), "in_sample", 200)

    # Normalise both DataFrames to DatetimeIndex + 'Close' column
    try:
        da = _normalize_price_df(df_a)
        db = _normalize_price_df(df_b)
    except Exception:
        log.exception("[%s] backfill_gap_bars: failed to normalise price DataFrames.", sid)
        return 0

    aligned = pd.DataFrame({"a": da["Close"], "b": db["Close"]}).dropna()

    # Only include dates newer than last valid zscore row
    if last_date is not None:
        cutoff = pd.Timestamp(last_date)
        if aligned.index.tz is not None and cutoff.tzinfo is None:
            cutoff = cutoff.tz_localize(aligned.index.tz)
        elif aligned.index.tz is None and cutoff.tzinfo is not None:
            cutoff = cutoff.tz_localize(None)
        aligned = aligned[aligned.index > cutoff]

    # Exclude bars newer than max_date (common[-1] will be processed by the
    # strategy on the first live poll — writing it here would duplicate that row).
    if max_date is not None:
        cutoff_max = pd.Timestamp(max_date)
        if aligned.index.tz is not None and cutoff_max.tzinfo is None:
            cutoff_max = cutoff_max.tz_localize(aligned.index.tz)
        elif aligned.index.tz is None and cutoff_max.tzinfo is not None:
            cutoff_max = cutoff_max.tz_localize(None)
        aligned = aligned[aligned.index <= cutoff_max]

    # Cap to max_bars most-recent bars
    if len(aligned) > max_bars:
        aligned = aligned.iloc[-max_bars:]

    if aligned.empty:
        log.debug("[%s] backfill_gap_bars: no new rows to fill.", sid)
        return 0

    import csv as _csv

    os.makedirs(monitor_dir, exist_ok=True)
    write_header = not os.path.isfile(path)
    rows_written = 0

    with open(path, "a", newline="") as fh:
        w = _csv.writer(fh)
        if write_header:
            w.writerow([
                "timestamp", "price_a", "price_b",
                "beta", "mu", "sigma",
                "zscore", "in_position", "cooldown", "next_reestimate_bar",
                "halflife_days",
            ])

        for ts, row in aligned.iterrows():
            price_a = float(row["a"])
            price_b = float(row["b"])
            spread  = math.log(max(price_a, 1e-12)) - beta * math.log(max(price_b, 1e-12))
            z       = (spread - mu) / sigma if sigma else float("nan")

            # Debug: log the last row being written
            if rows_written == 0:
                log.debug(
                    "[%s] backfill first row: date=%s pa=%.6f pb=%.6f β=%.4f μ=%.6f σ=%.8f z=%.4f",
                    sid, ts.strftime("%Y-%m-%d"), price_a, price_b, beta, mu, sigma, z,
                )

            w.writerow([
                ts.strftime("%Y-%m-%d"),
                f"{price_a:.6f}",
                f"{price_b:.6f}",
                f"{beta:.6f}",
                f"{mu:.6f}",
                f"{sigma:.8f}",
                f"{z:.6f}",
                0,   # in_position unknown during backfill; conservative = flat
                0,   # cooldown unknown
                "",  # next_reestimate_bar unknown
                halflife_text,
            ])
            rows_written += 1
            
            # Debug: log the last row being written
            if rows_written >= len(aligned):
                log.debug(
                    "[%s] backfill last row: date=%s pa=%.6f pb=%.6f β=%.4f μ=%.6f σ=%.8f z=%.4f",
                    sid, ts.strftime("%Y-%m-%d"), price_a, price_b, beta, mu, sigma, z,
                )

    log.info("[%s] backfill_gap_bars: appended %d rows to %s", sid, rows_written, path)
    return rows_written


def write_zscore_json(
    strategy:    "WFALiveStrategyBase",
    monitor_dir: str,
    store:       "StateStore",
    tail_bars:   int = 120,
) -> str:
    """Write (or overwrite) ``zscore_{sid}.json`` for the Streamlit dashboard.

    The JSON schema is::

        {
          "strategy_id": "Lag1",
          "generated_at": "2026-04-24T10:00:00Z",
          "params": {"beta": 1.23, "mu": -0.05, "sigma": 0.002},
          "bars": [
            {"date": "2026-04-23", "price_a": 1.0, "price_b": 1.0,
             "zscore": 1.8, "in_position": 0},
            ...
          ],
          "signals": [
            {"id": 1, "date": "2026-04-20", "direction": 1, "z": 2.1,
             "status": "done", "reason": "entry"},
            ...
          ]
        }

    Returns the path to the written file.
    """
    sid  = strategy._sid
    path = _json_path(sid, monitor_dir)

    # ── bars from monitor CSV ─────────────────────────────────────────────
    mon_path = _monitor_path(sid, monitor_dir)
    mon_df   = _read_monitor(mon_path)

    bars: list[dict] = []
    if not mon_df.empty and "zscore" in mon_df.columns:
        tail = mon_df.dropna(subset=["zscore"]).tail(tail_bars)
        for _, r in tail.iterrows():
            ts = r.get("timestamp")
            date_str = ts.strftime("%Y-%m-%d") if isinstance(ts, pd.Timestamp) else str(ts)
            bars.append({
                "date":        date_str,
                "price_a":     _safe_float(r.get("price_a")),
                "price_b":     _safe_float(r.get("price_b")),
                "zscore":      _safe_float(r.get("zscore")),
                "in_position": int(r.get("in_position", 0) or 0),
            })

    # ── signals from SQLite ───────────────────────────────────────────────
    signals: list[dict] = []
    try:
        rows = store.get_all_signals_for(sid)
        for r in rows:
            created = r.get("created_at", "")
            date_str = created[:10] if created else ""
            signals.append({
                "id":        r.get("id"),
                "date":      date_str,
                "direction": r.get("direction"),
                "z":         _safe_float(r.get("z_at_signal")),
                "status":    r.get("status"),
                "reason":    r.get("reason"),
            })
    except Exception:
        log.exception("[%s] write_zscore_json: could not load signals from store.", sid)

    # ── current params ────────────────────────────────────────────────────
    payload = {
        "strategy_id":   sid,
        "generated_at":  datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "params": {
            "beta":  _safe_float(getattr(strategy, "_is_beta",  None)),
            "mu":    _safe_float(getattr(strategy, "_is_mu",    None)),
            "sigma": _safe_float(getattr(strategy, "_is_sigma", None)),
        },
        "bars":    bars,
        "signals": signals,
    }

    os.makedirs(monitor_dir, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, separators=(",", ":"))
    os.replace(tmp, path)   # atomic on POSIX; best-effort on Windows

    log.debug("[%s] write_zscore_json: wrote %d bars, %d signals → %s", sid, len(bars), len(signals), path)
    return path


def make_chart_renderer(
    strategy:    "WFALiveStrategyBase",
    monitor_dir: str,
    store:       "StateStore",
    tail_bars:   int = 120,
) -> Callable[[], None]:
    """Return a zero-arg callable that regenerates ``zscore_{sid}.json``.

    Wire into ``strategy._chart_renderer`` after startup to keep the JSON
    fresh on every processed EOD bar::

        strategy._chart_renderer = make_chart_renderer(strategy, monitor_dir, store)
    """
    def _render() -> None:
        try:
            write_zscore_json(strategy, monitor_dir, store, tail_bars=tail_bars)
        except Exception:
            log.exception(
                "[%s] chart renderer error — JSON not updated this bar.", strategy._sid
            )

    return _render


# ── private utility ───────────────────────────────────────────────────────────

def _safe_float(v) -> Optional[float]:
    """Convert v to float, returning None for NaN/None/empty."""
    if v is None:
        return None
    try:
        f = float(v)
        return None if f != f else f  # NaN check
    except (TypeError, ValueError):
        return None
