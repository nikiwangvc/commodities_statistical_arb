# Implementation Plan — Walk-Forward Multi-Strategy + Live Trading

Based on `doc/request_summary.md`.  
Current date: 2026-04-16.  
Status: **DRAFT — awaiting user review before any code changes.**

---

## 1. Overview of Changes

| Area | Change |
|---|---|
| `src/nautilus/strategy.py` | Refactor into 3-level class hierarchy |
| `src/nautilus/state_store.py` | **New** — SQLite-based state persistence |
| `src/nautilus/twap_executor.py` | **New** — TWAP child-order manager |
| `src/nautilus/strategy_live_crypto.py` | **New** — Live crypto (Hyperliquid) strategy |
| `src/nautilus/strategy_live_future.py` | **New** — Live futures (IB) strategy |
| `src/cli/backtester_multi.py` | **New** — Multi-lag backtest runner |
| `src/cli/live_multi.py` | **New** — Live orchestrator |
| `src/cli/backtest.py` | Update to use new class names |

---

## 2. Three-Level Class Hierarchy

```
WFAStrategyBase          (Level 1 — abstract, common WFA logic)
├── WFABacktestStrategy  (Level 2 — NautilusTrader simulation)
└── WFALiveStrategyBase  (Level 2 — live abstract, persistence + TWAP)
    ├── WFALiveCryptoStrategy  (Level 3 — Hyperliquid)
    └── WFALiveFutureStrategy  (Level 3 — IB, T0/T1 semantics)
```

### Level 1 — `WFAStrategyBase` (abstract, stays in `strategy.py`)

Holds **all logic shared between backtest and live**:

- Rolling price buffer (`_prices_a`, `_prices_b`)
- IS/OOS window counter and re-estimate trigger
- `_estimate()` — Johansen, freeze β / μ / σ
- `_execute_signal()` — z-score logic, touch-and-return, cooldown, max holding period
- `_check_stop_loss_z()` — survival stop
- All `rec_*` lists for chart/CSV output

Abstract methods subclasses must implement:
- `_do_enter_tranche(direction, qty_a, qty_b, date_val, z, price_a, price_b)` — submit actual orders
- `_do_exit_all(price_a, price_b, date_val, z, reason)` — submit actual close orders
- `_get_nav() -> float` — read account NAV

`WFAStrategyConfig` stays unchanged and is shared by all levels.

### Level 2a — `WFABacktestStrategy` (backtest, `strategy.py`)

Inherits `WFAStrategyBase`.  
Implements abstract methods using **NautilusTrader's `submit_order`**:

- `_do_enter_tranche` → `self._submit_market()`
- `_do_exit_all` → `self._submit_market()` for net positions
- `_get_nav` → existing NautilusTrader portfolio API

This is the current `WFAStrategy` renamed and trimmed.  
`backtest.py` and `engine.py` are updated to import `WFABacktestStrategy`.

### Level 2b — `WFALiveStrategyBase` (abstract live base, `strategy.py`)

Inherits `WFAStrategyBase`.  
Adds live-specific concerns **without** implementing the adapter calls:

- Holds a `StateStore` reference
- Holds a `TwapExecutor` reference
- `_reconcile()` — on startup, reload open positions and pending TWAPs from DB
- Override `_enter_tranche` to run asset lock check before calling `_do_enter_tranche`
- Override `_exit_all` to update signal/position state after calling `_do_exit_all`
- Save β/μ/σ to `estimation_state` table after every `_estimate()` call

### Level 3a — `WFALiveCryptoStrategy` (`strategy_live_crypto.py`)

Inherits `WFALiveStrategyBase`.  
Calls **Hyperliquid REST/WS API** directly:

- `_do_enter_tranche` → `HyperliquidAdapter.place_twap()`
- `_do_exit_all` → `HyperliquidAdapter.close_twap()`
- `_get_nav` → `HyperliquidAdapter.get_account_value()`
- Execution is same-bar (no T0/T1 delay)

### Level 3b — `WFALiveFutureStrategy` (`strategy_live_future.py`)

Inherits `WFALiveStrategyBase`.  
Calls **IB (ib_insync)** API directly:

- `_do_enter_tranche` → stores signal as `scheduled`; fires at T1 open
- `_do_exit_all` → same T0/T1 pattern for exits
- `_get_nav` → `IBAdapter.get_account_value()`
- Handles contract roll events (see §9)

---

## 3. State Persistence — `state_store.py`

**Engine:** SQLite via `sqlite3` (stdlib, no extra dependencies).  
**Location:** `data/{type}/live/state.db` (one DB per universe type).

### Schema

#### `signals`
| column | type | notes |
|---|---|---|
| `id` | INTEGER PK AUTO | |
| `strategy_id` | TEXT | lag name, e.g. `Lag1` |
| `direction` | INTEGER | +1 entry / -1 exit |
| `z_at_signal` | REAL | |
| `qty_a` | REAL | |
| `qty_b` | REAL | |
| `status` | TEXT | see §7 |
| `reason` | TEXT | `entry` / `exit` / `stop_loss` / `max_holding_period` / `roll` / `end_of_day` |
| `created_at` | TEXT | ISO-8601 |
| `updated_at` | TEXT | ISO-8601 |

#### `positions`
| column | type | notes |
|---|---|---|
| `strategy_id` | TEXT | |
| `asset` | TEXT | symbol |
| `qty` | REAL | signed (positive = long) |
| `entry_price` | REAL | |
| `entry_date` | TEXT | |
| `signal_id` | INTEGER | FK → signals.id |

#### `twap_state`
| column | type | notes |
|---|---|---|
| `signal_id` | INTEGER | FK → signals.id |
| `leg` | TEXT | `A` or `B` |
| `total_qty` | REAL | |
| `executed_qty` | REAL | |
| `n_slices` | INTEGER | total TWAP slices |
| `slices_done` | INTEGER | |
| `interval_sec` | INTEGER | seconds between slices |
| `next_slice_at` | TEXT | ISO-8601 |
| `status` | TEXT | `running` / `done` / `cancelled` |

#### `estimation_state`
| column | type | notes |
|---|---|---|
| `strategy_id` | TEXT PK | |
| `beta` | REAL | |
| `mu` | REAL | |
| `sigma` | REAL | |
| `johansen_ok` | INTEGER | 0/1 |
| `bar_count` | INTEGER | bars seen at last estimate |
| `updated_at` | TEXT | |

#### `asset_locks`
| column | type | notes |
|---|---|---|
| `asset` | TEXT PK | |
| `strategy_id` | TEXT | strategy holding this asset |
| `acquired_at` | TEXT | |

### `StateStore` Public API

```python
class StateStore:
    def __init__(self, db_path: str) -> None

    # signals
    def upsert_signal(self, strategy_id, direction, z, qty_a, qty_b,
                      status, reason) -> int          # returns new signal id
    def update_signal_status(self, signal_id: int, status: str,
                              reason: str | None = None) -> None
    def get_pending_signals(self, strategy_id: str) -> list[dict]

    # positions
    def upsert_position(self, strategy_id, asset, qty, entry_price,
                        entry_date, signal_id) -> None
    def get_positions(self, strategy_id: str) -> list[dict]
    def clear_position(self, strategy_id: str, asset: str) -> None

    # TWAP
    def upsert_twap(self, signal_id, leg, total_qty, n_slices,
                    interval_sec) -> None
    def update_twap_progress(self, signal_id: int, leg: str,
                              slices_done: int, executed_qty: float) -> None
    def get_active_twaps(self) -> list[dict]

    # estimation
    def save_estimation(self, strategy_id, beta, mu, sigma,
                        johansen_ok, bar_count) -> None
    def load_estimation(self, strategy_id: str) -> dict | None

    # asset locks
    def acquire_lock(self, asset: str, strategy_id: str) -> bool
    def release_lock(self, asset: str, strategy_id: str) -> None
    def get_locks(self) -> dict[str, str]            # asset → strategy_id
```

---

## 4. TWAP Executor — `twap_executor.py`

Splits one-leg orders into time-sliced child orders.

```python
class TwapExecutor:
    def __init__(self, store: StateStore, adapter) -> None
    def schedule(self, signal_id, leg, asset, side,
                 total_qty, n_slices, interval_sec) -> None
    def tick(self) -> None          # call every ~1 s in live loop
    def cancel(self, signal_id: int, leg: str) -> None
    def resume_from_store(self) -> None   # on restart
```

- Each slice quantity: `qty = remaining_qty / slices_left` (avoids rounding drift)
- `tick()` inspects `next_slice_at <= now`; calls adapter to place child order
- Updates `twap_state` atomically **before** submitting (so a crash mid-fill still persists progress)
- On restart, `resume_from_store()` reloads all `status='running'` rows and schedules pending slices

---

## 5. Execution Adapters

### `src/tws/ib_adapter.py` — futures live

Thin wrapper around `ib_insync`:

```python
class IBAdapter:
    def connect(self, host: str, port: int, client_id: int) -> None
    def disconnect(self) -> None
    def get_account_value(self) -> float
    def get_open_positions(self) -> list[dict]
    def place_market_order(self, symbol, exchange, side, qty) -> str   # order_id
    def place_limit_order(self, symbol, exchange, side, qty, price) -> str
    def cancel_order(self, order_id: str) -> None
    def subscribe_daily_bars(self, symbols, exchange, callback) -> None
    def get_last_price(self, symbol, exchange) -> float
```

### `src/hyperliquid/hl_adapter.py` — crypto live

Thin wrapper around `hyperliquid-python-sdk`:

```python
class HyperliquidAdapter:
    def connect(self, wallet_address: str, private_key: str,
                testnet: bool = False) -> None
    def get_account_value(self) -> float
    def get_open_positions(self) -> list[dict]
    def place_market_order(self, symbol, side, qty) -> str   # order_id
    def cancel_order(self, order_id: str) -> None
    def subscribe_daily_bars(self, symbols: list[str], callback) -> None
    def get_mid_price(self, symbol: str) -> float
```

New directory: `src/hyperliquid/__init__.py` + `src/hyperliquid/hl_adapter.py`

---

## 6. Multi-Strategy Asset Conflict Resolution

All live strategies for a given universe type share one `StateStore` (same `state.db`).

**Asset lock protocol (inside `WFALiveStrategyBase._enter_tranche`):**

1. Call `store.acquire_lock(asset_a, strategy_id)` and `store.acquire_lock(asset_b, strategy_id)`.
2. If **either** call returns `False` (asset held by another strategy) → write signal as `failed`, log a warning, release any partial lock, return without placing any order.
3. On successful exit or stop, call `store.release_lock()` for both legs.
4. On restart, `_reconcile()` re-acquires locks for all rows found in the `positions` table.

No netting or position sharing between strategies — pure exclusivity per asset.

---

## 7. Signal Lifecycle — State Machine

```
[generated]
     │  funds OK, lock acquired, TWAP queued
     ▼
[scheduled]        ← futures only: waiting for T1 open
     │  first child order submitted
     ▼
[executing]
     │                     │
     ▼                     ▼
[completed]           [failed]
                  (no funds | lock conflict | adapter error)
```

**Persistence checkpoints (write-before-act):**

| Transition | When |
|---|---|
| `→ generated` | Before anything else, on first signal detection |
| `→ scheduled` | After NAV check and lock acquisition |
| `→ executing` | After first TWAP slice is submitted to adapter |
| `→ completed` | After all TWAP slices confirmed + position row written |
| `→ failed` | On any unrecoverable error; locks released; position cleared |

---

## 8. Futures T0 / T1 Execution Semantics

In `WFALiveFutureStrategy.on_bar`:

1. **T0 close**: `_execute_signal()` runs (inherited).  
   `_do_enter_tranche` saves signal as `scheduled` with `target_bar = current_bar + 1`; returns immediately without placing any order.
2. **T1 open** (next bar's open price arrives via IB real-time bar): the strategy checks for `scheduled` signals matching `strategy_id`; fires TWAP orders at T1 open price.
3. **Exit and stop-loss** follow the same T0/T1 pattern (no market-at-close).

---

## 9. Contract Rolling (`WFALiveFutureStrategy`)

```
detect_roll()
    → persist "roll_close" signal (status=generated)
    → TWAP-close current contract (status=executing → completed)
    → persist "roll_open" signal (status=generated)
    → wait for roll_close completed
    → TWAP-open new contract at same direction
    → update positions table with new contract symbol
```

Roll detection: compare the front-month symbol in `lags_cfg` against the symbol IB returns for the current position. Falls back to checking expiry date vs. current date.

---

## 10. New CLI Runners

### `src/cli/backtester_multi.py`

Wraps the existing `run_wfa_backtest()` from `engine.py`; adds:

- `--parallel N` flag: runs lags concurrently via `concurrent.futures.ProcessPoolExecutor`
- Writes `summary.csv` and `summary.json` to the run root directory
- Otherwise identical usage to `backtest.py`

```
python src/cli/backtester_multi.py --type crypto
python src/cli/backtester_multi.py --type future --parallel 4
```

### `src/cli/live_multi.py`

```
python src/cli/live_multi.py --type future --config src/config/live_future.json
python src/cli/live_multi.py --type crypto  --config src/config/live_crypto.json
```

Startup sequence:

1. Load `lags_{type}.json` + params JSON + new `live_{type}.json` (adapter credentials, TWAP settings)
2. Open `StateStore` (`data/{type}/live/state.db`)
3. Instantiate adapter (IB or Hyperliquid) and connect
4. For each lag: create live strategy instance, call `_reconcile()`
5. Start bar subscription; dispatch callbacks to all strategies
6. Run `TwapExecutor.tick()` in a 1-second timer loop
7. On SIGINT/SIGTERM: flush state, cancel pending TWAPs, disconnect adapter, exit

---

## 11. New Config File — `src/config/live_{type}.json`

Example (`live_future.json`):

```json
{
  "adapter": {
    "host": "127.0.0.1",
    "port": 7497,
    "client_id": 1
  },
  "twap": {
    "n_slices": 5,
    "interval_sec": 60
  },
  "state_db": "data/future/live/state.db",
  "monitor_dir": "data/future/live"
}
```

Example (`live_crypto.json`):

```json
{
  "adapter": {
    "wallet_address": "",
    "private_key_env": "HL_PRIVATE_KEY",
    "testnet": true
  },
  "twap": {
    "n_slices": 3,
    "interval_sec": 30
  },
  "state_db": "data/crypto/live/state.db",
  "monitor_dir": "data/crypto/live"
}
```

Note: `private_key_env` is an **environment variable name**, not the key itself — the key is never stored in the config file.

---

## 12. Monitoring Output

Each live strategy writes/appends to `data/{type}/live/monitor_{lag_name}.csv` on every bar:

| column | description |
|---|---|
| `timestamp` | ISO-8601 |
| `beta` | current hedge ratio |
| `mu` | IS mean spread |
| `sigma` | IS spread std-dev |
| `zscore` | current z-score |
| `in_position` | 0 / 1 |
| `cooldown` | 0 / 1 |
| `next_reestimate_bar` | bar index of next IS/OOS boundary |

Optional: if `prometheus_client` is installed and `--metrics-port` is passed, expose gauges on that port.

---

## 13. Updates to Existing Files

| File | Change |
|---|---|
| `src/nautilus/strategy.py` | Add `WFAStrategyBase` (abstract), add `WFALiveStrategyBase` (abstract), rename `WFAStrategy` → `WFABacktestStrategy`; keep all in same file |
| `src/nautilus/engine.py` | Change import to `WFABacktestStrategy` |
| `src/cli/backtest.py` | Change import to `WFABacktestStrategy` (one-line change) |
| `requires.txt` | Add `hyperliquid-python-sdk` |

---

## 14. Delivery Sequence (suggested order)

| Step | Deliverable |
|---|---|
| 1 | Refactor `strategy.py` → base + backtest; update `engine.py` + `backtest.py`; verify existing tests pass |
| 2 | Implement `state_store.py` with full schema and tested `StateStore` class |
| 3 | Implement `twap_executor.py` |
| 4 | Implement `WFALiveStrategyBase` in `strategy.py` |
| 5 | Implement `src/tws/ib_adapter.py` + `WFALiveFutureStrategy` |
| 6 | Implement `src/hyperliquid/hl_adapter.py` + `WFALiveCryptoStrategy` |
| 7 | Implement `backtester_multi.py` |
| 8 | Implement `live_multi.py` |

---

## 15. Out of Scope (this phase)

- Risk manager / portfolio-level drawdown circuit breaker
- Intraday TWAP with order-book / tick data feed
- Live crypto contract rolling (perpetuals don't roll)
- Prometheus endpoint (optional; off by default)
- Automated Johansen re-universe (adding/removing pairs)

---

## 16. Open Questions for User

1. **Class file split**: keep `WFAStrategyBase`, `WFABacktestStrategy`, and `WFALiveStrategyBase` all in `strategy.py`, or split into `strategy_base.py` / `strategy_backtest.py` / `strategy_live_base.py`?

answer : Please split

2. **TWAP defaults**: proposed futures = 5 slices / 60 s apart, crypto = 3 slices / 30 s apart — acceptable?
answer : we can adjust parameter from json.
         we will split order by national , default 10k
3. **Hyperliquid SDK**: use official `hyperliquid-python-sdk` or a raw REST wrapper?

answer : use official of nautilus. don't use sdk
```
1. Do you need the Hyperliquid SDK?
No. You should not use the official Hyperliquid Python SDK alongside Nautilus for your core trading logic.

Nautilus has its own built-in HyperliquidDataClient and HyperliquidExecutionClient.

The adapter handles the low-level WebSocket/REST connections and EIP-712 signing (the complex cryptography Hyperliquid requires) automatically.

Using the SDK inside a Nautilus strategy would break the "event-driven" architecture and lose the backtest-live code parity that makes Nautilus powerful.

2. How to Configure Hyperliquid in Nautilus
Instead of manual API calls, you define your credentials in a HyperliquidExecClientConfig.

Python
from nautilus_trader.live.config import LiveTradingNodeConfig
from nautilus_trader.adapters.hyperliquid.config import HyperliquidDataClientConfig
from nautilus_trader.adapters.hyperliquid.config import HyperliquidExecClientConfig

# Setup Execution Client (Private)
exec_config = HyperliquidExecClientConfig(
    api_key="YOUR_PRIVATE_KEY",  # Or use env var HYPERLIQUID_PK
    testnet=False,               # Set to True for testnet
)

# Setup Data Client (Public)
data_config = HyperliquidDataClientConfig(testnet=False)

# Add to your Live Node
node_config = LiveTradingNodeConfig(
    exec_client_configs=[exec_config],
    data_client_configs=[data_config],
)

```
4. **Futures T1 order type**: `MKT` at open, or limit at open price with a timeout?

answer : we will use market order always
in IB, we must use combined order.

5. **State DB scope**: one shared `state.db` per universe type (proposed), or one per lag?
answer : per universe type
6. **`backtester_multi.py` vs `backtest.py`**: replace `backtest.py` or keep both?
answer : keep both
