"""SQLite-backed state store for live trading.

Persists signals, positions, TWAP state, estimation parameters, and asset locks
across restarts.  One StateStore instance is shared by all strategies running in
the same universe type (one DB file per type: future / crypto).

All writes are wrapped in explicit transactions so a crash between two SQL
statements never leaves the DB in a partial state (WAL journal ensures
readers are never blocked by writers).

Schema
------
  signals          — signal lifecycle records
  positions        — open position per (strategy_id, asset)
  twap_state       — TWAP child-order progress per (signal_id, leg)
  estimation_state — latest β / μ / σ per strategy
  asset_locks      — which strategy owns which asset
"""
from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Optional

log = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────── DDL ──

_DDL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS signals (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy_id  TEXT    NOT NULL,
    direction    INTEGER NOT NULL,
    z_at_signal  REAL    NOT NULL,
    qty_a        REAL    NOT NULL,
    qty_b        REAL    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'generated',
    reason       TEXT,
    created_at   TEXT    NOT NULL,
    updated_at   TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS positions (
    strategy_id  TEXT NOT NULL,
    asset        TEXT NOT NULL,
    qty          REAL NOT NULL,
    entry_price  REAL NOT NULL,
    entry_date   TEXT NOT NULL,
    signal_id    INTEGER REFERENCES signals(id),
    PRIMARY KEY (strategy_id, asset)
);

CREATE TABLE IF NOT EXISTS twap_state (
    signal_id    INTEGER NOT NULL REFERENCES signals(id),
    leg          TEXT    NOT NULL,
    asset        TEXT    NOT NULL DEFAULT '',
    side         TEXT    NOT NULL DEFAULT '',
    mode         TEXT    NOT NULL DEFAULT 'exit',
    task_type    TEXT    NOT NULL DEFAULT 'signal_open',
    total_qty    REAL    NOT NULL,
    executed_qty REAL    NOT NULL DEFAULT 0,
    n_slices     INTEGER NOT NULL,
    slices_done  INTEGER NOT NULL DEFAULT 0,
    interval_sec INTEGER NOT NULL,
    next_slice_at TEXT,
    status       TEXT    NOT NULL DEFAULT 'running',
    PRIMARY KEY (signal_id, leg)
);

CREATE TABLE IF NOT EXISTS estimation_state (
    strategy_id    TEXT NOT NULL PRIMARY KEY,
    beta           REAL NOT NULL,
    mu             REAL NOT NULL,
    sigma          REAL NOT NULL,
    johansen_ok    INTEGER NOT NULL DEFAULT 1,
    bar_count      INTEGER NOT NULL DEFAULT 0,
    cooling_off    INTEGER NOT NULL DEFAULT 0,
    cooldown_z_sign INTEGER NOT NULL DEFAULT 0,
    last_bar_date  TEXT,
    last_z_score   REAL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS asset_locks (
    asset        TEXT NOT NULL PRIMARY KEY,
    strategy_id  TEXT NOT NULL,
    acquired_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_signals_sid_status
    ON signals(strategy_id, status);

CREATE TABLE IF NOT EXISTS contract_state (
    symbol       TEXT NOT NULL PRIMARY KEY,
    local_symbol TEXT NOT NULL DEFAULT '',
    expiry       TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roll_history (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    leg_id         TEXT    NOT NULL,
    roll_date      TEXT    NOT NULL,
    reason         TEXT    NOT NULL DEFAULT '',
    front_expiry   TEXT    NOT NULL,
    front_local    TEXT    NOT NULL DEFAULT '',
    back_expiry    TEXT    NOT NULL DEFAULT '',
    back_local     TEXT    NOT NULL DEFAULT '',
    adj_ratio      REAL    NOT NULL DEFAULT 1.0,
    cum_adj_factor REAL    NOT NULL DEFAULT 1.0,
    created_at     TEXT    NOT NULL,
    UNIQUE(leg_id, front_expiry)
);

CREATE INDEX IF NOT EXISTS idx_roll_history_leg_date
    ON roll_history(leg_id, roll_date);
"""

# Additive migrations — safe to apply on an existing DB.
_MIGRATIONS: list[str] = [
"ALTER TABLE estimation_state ADD COLUMN current_halflife REAL",
    "ALTER TABLE estimation_state ADD COLUMN halflife_sufficient_data INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE estimation_state ADD COLUMN halflife_mean_reverting INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE estimation_state ADD COLUMN halflife_alpha REAL",
     # v4 migrations — contract-state tracking (roll-while-stopped detection)
    """CREATE TABLE IF NOT EXISTS contract_state (
        symbol       TEXT NOT NULL PRIMARY KEY,
        local_symbol TEXT NOT NULL DEFAULT '',
        expiry       TEXT NOT NULL,
        updated_at   TEXT NOT NULL
    )""",
    # v5 migrations — roll-history table
    """CREATE TABLE IF NOT EXISTS roll_history (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        leg_id         TEXT    NOT NULL,
        roll_date      TEXT    NOT NULL,
        reason         TEXT    NOT NULL DEFAULT '',
        front_expiry   TEXT    NOT NULL,
        front_local    TEXT    NOT NULL DEFAULT '',
        back_expiry    TEXT    NOT NULL DEFAULT '',
        back_local     TEXT    NOT NULL DEFAULT '',
        adj_ratio      REAL    NOT NULL DEFAULT 1.0,
        cum_adj_factor REAL    NOT NULL DEFAULT 1.0,
        created_at     TEXT    NOT NULL,
        UNIQUE(leg_id, front_expiry)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_roll_history_leg_date ON roll_history(leg_id, roll_date)",
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")


class StateStore:
    """Thread-safe SQLite state store for live strategies."""

    def __init__(self, db_path: str, monitor_dir: Optional[str] = None) -> None:
        import os
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._db_path    = db_path
        self._monitor_dir = monitor_dir
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_DDL)
        self._conn.commit()
        self._migrate()
        log.info("StateStore opened: %s", db_path)

    def _migrate(self) -> None:
        """Apply additive column migrations — safe to run on an existing DB."""
        for stmt in _MIGRATIONS:
            try:
                with self._lock:
                    self._conn.execute(stmt)
                    self._conn.commit()
            except sqlite3.OperationalError:
                pass  # Column/index already exists — normal on subsequent runs.

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ── signals ───────────────────────────────────────────────────────────

    def upsert_signal(
        self,
        strategy_id: str,
        direction:   int,
        z:           float,
        qty_a:       float,
        qty_b:       float,
        status:      str = "generated",
        reason:      Optional[str] = None,
    ) -> int:
        """Insert a new signal row and return its id."""
        now = _now_iso()
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    """INSERT INTO signals
                       (strategy_id, direction, z_at_signal, qty_a, qty_b,
                        status, reason, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    (strategy_id, direction, z, qty_a, qty_b,
                     status, reason, now, now),
                )
                return cur.lastrowid  # type: ignore[return-value]

    def update_signal_status(
        self,
        signal_id: int,
        status:    str,
        reason:    Optional[str] = None,
    ) -> None:
        now = _now_iso()
        with self._lock:
            with self._conn:
                if reason is not None:
                    self._conn.execute(
                        "UPDATE signals SET status=?, reason=?, updated_at=? WHERE id=?",
                        (status, reason, now, signal_id),
                    )
                else:
                    self._conn.execute(
                        "UPDATE signals SET status=?, updated_at=? WHERE id=?",
                        (status, now, signal_id),
                    )

    def get_pending_signals(self, strategy_id: str) -> list[dict]:
        """Return signals with status in (generated, scheduled, executing)."""
        with self._lock:
            cur = self._conn.execute(
                """SELECT * FROM signals
                   WHERE strategy_id=? AND status IN ('generated','scheduled','executing')
                   ORDER BY id""",
                (strategy_id,),
            )
            return [dict(r) for r in cur.fetchall()]

    def get_signal(self, signal_id: int) -> Optional[dict]:
        """Return a single signal row by id, or None."""
        with self._lock:
            cur = self._conn.execute(
                """SELECT id, strategy_id, direction, z_at_signal,
                          qty_a, qty_b, status, reason, created_at, updated_at
                   FROM signals WHERE id=?""",
                (signal_id,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    def get_all_signals_for(self, strategy_id: str, limit: int = 500) -> list[dict]:
        """Return the most recent ``limit`` signals for ``strategy_id`` (newest first)."""
        with self._lock:
            cur = self._conn.execute(
                """SELECT id, strategy_id, direction, z_at_signal,
                          qty_a, qty_b, status, reason, created_at, updated_at
                   FROM signals
                   WHERE strategy_id=?
                   ORDER BY id DESC
                   LIMIT ?""",
                (strategy_id, limit),
            )
            return [dict(r) for r in cur.fetchall()]

    # ── positions ─────────────────────────────────────────────────────────

    def upsert_position(
        self,
        strategy_id: str,
        asset:       str,
        qty:         float,
        entry_price: float,
        entry_date:  str,
        signal_id:   Optional[int] = None,
    ) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """INSERT INTO positions (strategy_id, asset, qty, entry_price, entry_date, signal_id)
                       VALUES (?,?,?,?,?,?)
                       ON CONFLICT(strategy_id, asset) DO UPDATE SET
                         qty=excluded.qty,
                         entry_price=excluded.entry_price,
                         entry_date=excluded.entry_date,
                         signal_id=excluded.signal_id""",
                    (strategy_id, asset, qty, entry_price, entry_date, signal_id),
                )

    def get_positions(self, strategy_id: str) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM positions WHERE strategy_id=?", (strategy_id,)
            )
            return [dict(r) for r in cur.fetchall()]

    def clear_position(self, strategy_id: str, asset: str) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "DELETE FROM positions WHERE strategy_id=? AND asset=?",
                    (strategy_id, asset),
                )

    # ── contract state (roll-while-stopped detection) ─────────────────────

    def save_contract_state(self, symbol: str, local_symbol: str, expiry: str) -> None:
        """Persist the active front-month contract for *symbol*.

        Called once per symbol after managers are built at startup and again
        whenever a live roll fires.  On the *next* restart these values are
        compared with the freshly-identified front-month to detect a roll that
        occurred while the system was stopped.
        """
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """INSERT INTO contract_state (symbol, local_symbol, expiry, updated_at)
                       VALUES (?,?,?,?)
                       ON CONFLICT(symbol) DO UPDATE SET
                         local_symbol=excluded.local_symbol,
                         expiry=excluded.expiry,
                         updated_at=excluded.updated_at""",
                    (symbol, local_symbol, expiry, _now_iso()),
                )

    def load_contract_state(self, symbol: str) -> Optional[dict]:
        """Return the previously saved contract state for *symbol*, or None."""
        with self._lock:
            cur = self._conn.execute(
                "SELECT symbol, local_symbol, expiry, updated_at "
                "FROM contract_state WHERE symbol=?",
                (symbol,),
            )
            row = cur.fetchone()
            return dict(row) if row else None

    # ── TWAP ─────────────────────────────────────────────────────────────

    def upsert_twap(
        self,
        signal_id:    int,
        leg:          str,
        asset:        str,
        side:         str,
        total_qty:    float,
        n_slices:     int,
        interval_sec: int,
        mode:         str = "exit",
        task_type:    str = "signal_open",
    ) -> None:
        """Insert or reset a TWAP entry for (signal_id, leg)."""
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """INSERT INTO twap_state
                       (signal_id, leg, asset, side, mode, task_type, total_qty,
                        executed_qty, n_slices, slices_done, interval_sec,
                        next_slice_at, status)
                       VALUES (?,?,?,?,?,?,?,0,?,0,?,?,'running')
                       ON CONFLICT(signal_id, leg) DO UPDATE SET
                         asset=excluded.asset,
                         side=excluded.side,
                         mode=excluded.mode,
                         task_type=excluded.task_type,
                         total_qty=excluded.total_qty,
                         n_slices=excluded.n_slices,
                         interval_sec=excluded.interval_sec,
                         status='running'""",
                    (signal_id, leg, asset, side, mode, task_type, total_qty,
                     n_slices, interval_sec, _now_iso()),
                )

    def update_twap_progress(
        self,
        signal_id:     int,
        leg:           str,
        slices_done:   int,
        executed_qty:  float,
        next_slice_at: Optional[str] = None,
        status:        str = "running",
    ) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """UPDATE twap_state
                       SET slices_done=?, executed_qty=?, next_slice_at=?, status=?
                       WHERE signal_id=? AND leg=?""",
                    (slices_done, executed_qty, next_slice_at, status, signal_id, leg),
                )

    def get_active_twaps(self) -> list[dict]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM twap_state WHERE status='running'"
            )
            return [dict(r) for r in cur.fetchall()]

    def clear_twap_state(self, strategy_id: Optional[str] = None) -> None:
        """Delete twap_state rows.

        If ``strategy_id`` is given, only rows belonging to that strategy's
        signals are removed (scoped delete).  Without it, all rows are cleared
        (use for testing / manual DB maintenance only).
        """
        with self._lock:
            with self._conn:
                if strategy_id is not None:
                    count = self._conn.execute(
                        """SELECT COUNT(*) FROM twap_state
                           WHERE signal_id IN (
                               SELECT id FROM signals WHERE strategy_id=?
                           )""",
                        (strategy_id,),
                    ).fetchone()[0]
                    self._conn.execute(
                        """DELETE FROM twap_state
                           WHERE signal_id IN (
                               SELECT id FROM signals WHERE strategy_id=?
                           )""",
                        (strategy_id,),
                    )
                else:
                    count = self._conn.execute(
                        "SELECT COUNT(*) FROM twap_state"
                    ).fetchone()[0]
                    self._conn.execute("DELETE FROM twap_state")
        log.info(
            "clear_twap_state%s: removed %d row(s)",
            f"[{strategy_id}]" if strategy_id else "",
            count,
        )

    # ── estimation state ─────────────────────────────────────────────────

    def save_estimation(
        self,
        strategy_id: str,
        beta:        float,
        mu:          float,
        sigma:       float,
        johansen_ok: bool,
        bar_count:   int,
        cooling_off:     bool = False,
        cooldown_z_sign: int  = 0,
        current_halflife: Optional[float] = None,
        halflife_sufficient_data: bool = False,
        halflife_mean_reverting: bool = False,
        halflife_alpha: Optional[float] = None,
    ) -> None:
        now = _now_iso()
        with self._lock:
            with self._conn:
                self._conn.execute(
"""INSERT INTO estimation_state
                        (strategy_id, beta, mu, sigma, johansen_ok, bar_count,
                         cooling_off, cooldown_z_sign, current_halflife,
                         halflife_sufficient_data, halflife_mean_reverting, halflife_alpha,
                         updated_at)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                        ON CONFLICT(strategy_id) DO UPDATE SET
                          beta=excluded.beta, mu=excluded.mu, sigma=excluded.sigma,
                          johansen_ok=excluded.johansen_ok,
                          bar_count=excluded.bar_count,
                          cooling_off=excluded.cooling_off,
                          cooldown_z_sign=excluded.cooldown_z_sign,
                          current_halflife=excluded.current_halflife,
                          halflife_sufficient_data=excluded.halflife_sufficient_data,
                          halflife_mean_reverting=excluded.halflife_mean_reverting,
                          halflife_alpha=excluded.halflife_alpha,
                          updated_at=excluded.updated_at""",
                    (strategy_id, beta, mu, sigma, int(johansen_ok), bar_count,
                     int(cooling_off), cooldown_z_sign,
                     current_halflife,
                     int(halflife_sufficient_data), int(halflife_mean_reverting), halflife_alpha,
                     now),
                )

    def load_estimation(self, strategy_id: str) -> Optional[dict]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM estimation_state WHERE strategy_id=?", (strategy_id,)
            )
            row = cur.fetchone()
            return dict(row) if row else None

    # ── asset locks ──────────────────────────────────────────────────────

    def acquire_lock(self, asset: str, strategy_id: str) -> bool:
        """Attempt to lock ``asset`` for ``strategy_id``.

        Returns True if acquired (or already owned by this strategy).
        Returns False if another strategy holds the lock.
        """
        now = _now_iso()
        try:
            with self._lock:
                with self._conn:
                    row = self._conn.execute(
                        "SELECT strategy_id FROM asset_locks WHERE asset=?", (asset,)
                    ).fetchone()
                    if row is not None:
                        if row["strategy_id"] == strategy_id:
                            return True   # already owned by us
                        log.warning(
                            "Lock DENIED: asset=%s held by %s, requested by %s",
                            asset, row["strategy_id"], strategy_id,
                        )
                        return False
                    self._conn.execute(
                        "INSERT INTO asset_locks (asset, strategy_id, acquired_at) VALUES (?,?,?)",
                        (asset, strategy_id, now),
                    )
                    return True
        except sqlite3.IntegrityError:
            # Concurrent INSERT lost the race.
            return False

    def release_lock(self, asset: str, strategy_id: str) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "DELETE FROM asset_locks WHERE asset=? AND strategy_id=?",
                    (asset, strategy_id),
                )

    def release_all_locks(self, strategy_id: str) -> None:
        """Release every lock held by ``strategy_id`` — called on emergency stop."""
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "DELETE FROM asset_locks WHERE strategy_id=?", (strategy_id,)
                )

    def get_locks(self) -> dict[str, str]:
        """Return {asset: strategy_id} for all current locks."""
        with self._lock:
            cur = self._conn.execute("SELECT asset, strategy_id FROM asset_locks")
            return {r["asset"]: r["strategy_id"] for r in cur.fetchall()}

    # ── last processed bar date ──────────────────────────────────────────

    def get_last_bar_date(self, strategy_id: str) -> Optional[str]:
        """Return the ISO date string of the last fully processed bar, or None."""
        with self._lock:
            cur = self._conn.execute(
                "SELECT last_bar_date FROM estimation_state WHERE strategy_id=?",
                (strategy_id,),
            )
            row = cur.fetchone()
            return row["last_bar_date"] if row else None

    def set_last_bar_date(self, strategy_id: str, date_str: str, z_score: float | None = None) -> None:
        """Persist the last processed bar date and optionally the z-score for ``strategy_id``."""
        now = _now_iso()
        with self._lock:
            with self._conn:
                if z_score is not None:
                    self._conn.execute(
                        "UPDATE estimation_state SET last_bar_date=?, last_z_score=?, updated_at=? WHERE strategy_id=?",
                        (date_str, z_score, now, strategy_id),
                    )
                else:
                    self._conn.execute(
                        "UPDATE estimation_state SET last_bar_date=?, updated_at=? WHERE strategy_id=?",
                        (date_str, now, strategy_id),
                    )

    # ── roll history ─────────────────────────────────────────────────────

    def save_roll_event(
        self,
        leg_id:         str,
        roll_date:      str,
        reason:         str,
        front_expiry:   str,
        front_local:    str,
        back_expiry:    str,
        back_local:     str,
        adj_ratio:      float,
        cum_adj_factor: float,
    ) -> None:
        """Persist one roll event for *leg_id*.

        Uses INSERT OR IGNORE on the UNIQUE(leg_id, front_expiry) constraint
        so replaying historical rolls from the stitcher on every restart is
        safe — duplicate rows are silently dropped.
        """
        now = _now_iso()
        with self._lock:
            with self._conn:
                self._conn.execute(
                    """INSERT OR IGNORE INTO roll_history
                       (leg_id, roll_date, reason, front_expiry, front_local,
                        back_expiry, back_local, adj_ratio, cum_adj_factor, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (leg_id, roll_date, reason, front_expiry, front_local,
                     back_expiry, back_local, adj_ratio, cum_adj_factor, now),
                )

    def load_roll_history(self, leg_id: str) -> list[dict]:
        """Return all roll events for *leg_id* sorted chronologically (oldest first)."""
        with self._lock:
            cur = self._conn.execute(
                """SELECT id, leg_id, roll_date, reason, front_expiry, front_local,
                          back_expiry, back_local, adj_ratio, cum_adj_factor, created_at
                   FROM roll_history
                   WHERE leg_id=?
                   ORDER BY roll_date ASC, id ASC""",
                (leg_id,),
            )
            return [dict(r) for r in cur.fetchall()]

    def get_latest_roll(self, leg_id: str) -> Optional[dict]:
        """Return the most recent roll event for *leg_id*, or None."""
        with self._lock:
            cur = self._conn.execute(
                """SELECT id, leg_id, roll_date, reason, front_expiry, front_local,
                          back_expiry, back_local, adj_ratio, cum_adj_factor, created_at
                   FROM roll_history
                   WHERE leg_id=?
                   ORDER BY roll_date DESC, id DESC
                   LIMIT 1""",
                (leg_id,),
            )
            row = cur.fetchone()
            return dict(row) if row else None
