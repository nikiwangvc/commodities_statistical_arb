"""Data loading functions with Streamlit caching."""
from __future__ import annotations
import sqlite3
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

# Local imports
from .config import ROOT, CACHE_TTL_FAST, CACHE_TTL_MEDIUM, CACHE_TTL_SLOW
from .utils import get_universe_type, load_lags_config, load_backtest_params

# Global state set by main after parsing args
UNIVERSE: str = "crypto"
DATA_DIR: Path = None  # type: ignore
MON_DIR: Path = None   # type: ignore
DB_PATH: Path = None   # type: ignore

MONITOR_COLUMNS = [
    "timestamp", "price_a", "price_b", "beta", "mu", "sigma", "zscore",
    "in_position", "cooldown", "next_reestimate_bar", "halflife_days",
]


def _read_monitor_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, header=None, names=MONITOR_COLUMNS, skiprows=1)


def init_paths(universe: str | None = None) -> None:
    """Initialise data paths based on universe type."""
    global UNIVERSE, DATA_DIR, MON_DIR, DB_PATH
    UNIVERSE = universe or get_universe_type()
    DATA_DIR = ROOT / "data" / UNIVERSE / "live"
    MON_DIR = DATA_DIR / "monitor"
    DB_PATH = DATA_DIR / "state.db"


# ── Portfolio NAV ───────────────────────────────────────────────────────────────

@st.cache_data(ttl=CACHE_TTL_FAST)
def load_nav() -> pd.DataFrame:
    """Load portfolio NAV time series."""
    path = MON_DIR / "portfolio_nav.csv"
    if not path.exists():
        return pd.DataFrame(columns=["timestamp_utc", "nav", "open_tranches"])
    df = pd.read_csv(path, parse_dates=["timestamp_utc"])
    return df.sort_values("timestamp_utc")


# ── Monitor CSVs ────────────────────────────────────────────────────────────────

@st.cache_data(ttl=CACHE_TTL_FAST)
def load_monitor(strategy_id: str) -> pd.DataFrame:
    """Load monitor_<strategy_id>.csv."""
    path = MON_DIR / f"monitor_{strategy_id}.csv"
    if not path.exists():
        return pd.DataFrame()
    df = _read_monitor_csv(path)
    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    return df


# ── SQLite state ────────────────────────────────────────────────────────────────

@st.cache_data(ttl=CACHE_TTL_FAST)
def load_signals() -> pd.DataFrame:
    """Load recent signals from state DB."""
    if not DB_PATH.exists():
        return pd.DataFrame()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            """SELECT id, strategy_id, direction, z_at_signal,
                      qty_a, qty_b, status, reason, created_at, updated_at
               FROM signals
               ORDER BY id DESC
               LIMIT 200"""
        )
        rows = [dict(r) for r in cur.fetchall()]
    return pd.DataFrame(rows) if rows else pd.DataFrame()


@st.cache_data(ttl=CACHE_TTL_FAST)
def load_positions() -> pd.DataFrame:
    """Load open positions from state DB."""
    if not DB_PATH.exists():
        return pd.DataFrame()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute("SELECT * FROM positions")
        rows = [dict(r) for r in cur.fetchall()]
    return pd.DataFrame(rows) if rows else pd.DataFrame()


@st.cache_data(ttl=CACHE_TTL_FAST)
def load_estimation() -> pd.DataFrame:
    """Load estimation state from DB."""
    if not DB_PATH.exists():
        return pd.DataFrame()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute("SELECT * FROM estimation_state ORDER BY strategy_id")
        rows = [dict(r) for r in cur.fetchall()]
    return pd.DataFrame(rows) if rows else pd.DataFrame()


@st.cache_data(ttl=CACHE_TTL_MEDIUM)
def load_roll_history() -> pd.DataFrame:
    """Load contract roll history (futures only)."""
    if not DB_PATH.exists():
        return pd.DataFrame()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            """
            SELECT leg_id, roll_date, reason, front_expiry, back_expiry,
                   adj_ratio, cum_adj_factor, created_at
            FROM roll_history
            ORDER BY id DESC
            LIMIT 100
            """
        )
        rows = [dict(r) for r in cur.fetchall()]
    return pd.DataFrame(rows) if rows else pd.DataFrame()


@st.cache_data(ttl=CACHE_TTL_MEDIUM)
def load_active_twaps() -> pd.DataFrame:
    """Load active TWAP executions from state DB."""
    if not DB_PATH.exists():
        return pd.DataFrame()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            """
            SELECT t.signal_id, s.strategy_id, t.leg, t.asset, t.side,
                   t.mode, t.task_type,
                   t.slices_done, t.n_slices, t.executed_qty, t.total_qty,
                   t.status, t.next_slice_at
            FROM twap_state t
            JOIN signals s ON s.id = t.signal_id
            WHERE t.status = ?
            ORDER BY t.signal_id
            """,
            ("running",),
        )
        rows = [dict(r) for r in cur.fetchall()]
    return pd.DataFrame(rows) if rows else pd.DataFrame()


# ── JSON sidecar & metadata ─────────────────────────────────────────────────────

@st.cache_data(ttl=CACHE_TTL_FAST)
def load_zscore_json(strategy_id: str) -> dict | None:
    """Load zscore_<strategy_id>.json sidecar if present."""
    path = MON_DIR / f"zscore_{strategy_id}.json"
    if not path.exists():
        return None
    try:
        import json as _json
        with open(path, encoding="utf-8") as fh:
            return _json.load(fh)
    except Exception:
        return None


@st.cache_data(ttl=CACHE_TTL_SLOW)
def load_assets_map(universe: str, root: Path) -> dict[str, str]:
    """Return {strategy_id: 'A/B'} from lags_<type>.json."""
    lags = load_lags_config(universe, root)
    return {
        sid: "/".join(data.get("Assets", []))
        for sid, data in lags.items()
        if isinstance(data, dict)
    }


@st.cache_data(ttl=CACHE_TTL_FAST)
def load_last_bar_dates() -> dict[str, str]:
    """Return {strategy_id: date_str} for the last row in each monitor CSV."""
    if not MON_DIR.exists():
        return {}
    result: dict[str, str] = {}
    for path in MON_DIR.glob("monitor_*.csv"):
        sid = path.stem.replace("monitor_", "")
        try:
            df = _read_monitor_csv(path)
            if "timestamp" in df.columns and not df.empty:
                result[sid] = str(df["timestamp"].iloc[-1])[:10]
        except Exception:
            pass
    return result


def get_entry_exit_thresholds(universe: str, root: Path) -> tuple[float, float, float]:
    """Load entry/exit/stop thresholds from backtest_params."""
    bp = load_backtest_params(universe, root)
    entry_z = float(bp.get("entry_z", 2.0))
    exit_z = float(bp.get("exit_z", 0.0))
    stop_z = float(bp.get("stop_loss_z", 6.0))
    return entry_z, exit_z, stop_z
