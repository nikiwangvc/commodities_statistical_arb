# Future Live Trading Flow

## Overview
This document details the trading flow for the IB/TWAP futures live trading system, focusing on position opening and closing mechanisms.

## 1. Entry Point (`src/runners/future/runner.py`)

### `_run_future_async` Function
1. **Initialization**:
   - Resolves paths for state database and monitor directory
   - Creates StateStore instance
   - Initializes IBAdapter for Interactive Brokers connection

2. **Connection Setup**:
   - Attempts async connection to IB using configured host, port, and client ID
   - On failure: logs error, closes store, and exits
   - On success: logs connection details

3. **Watchdog Setup**:
   - Starts IBAdapter watchdog for fatal error detection
   - If watchdog triggers: logs critical error and initiates shutdown via SystemExit
   - Continues without watchdog if setup fails

4. **Orchestrator Initialization**:
   - Creates FutureLiveOrchestrator with configuration, store, adapter, and monitor directory

5. **Execution Flow**:
   - Builds orchestrator components (strategies, managers, etc.)
   - Runs main trading loop until stopped
   - Handles KeyboardInterrupt and unexpected exceptions
   - Finally: shuts down orchestrator with optional position flattening

### Public Interface
- `run_future(lags_cfg, params, live_cfg, flatten_on_exit=False)`: Synchronous entry point that runs the async function

## 2. Orchestrator (`src/runners/future/orchestrator.py`)

### Class: `FutureLiveOrchestrator`
Inherits from `_DailyBarMixin` and `_CleanupMixin`

#### Initialization (`__init__`)
- Stores configuration references
- Initializes internal state:
  - `_nav_csv`: Path for portfolio NAV tracking
  - `strategies`: List to hold strategy instances
  - `_managers`: Dictionary mapping symbols to LiveContractManager instances
  - `_executor`: TwapExecutor reference (set during build)
  - `_nav_monitor`: PortfolioNavMonitor for tracking
  - `_stop_event`: AsyncEvent for graceful shutdown
  - Symbol exchange mappings and back-month alias detection

#### Build Phase (`build`)
1. **Executor Setup**: Creates TwapExecutor with store reference
2. **Manager/Series Creation**: Calls `build_managers_and_series` to:
   - Download historical data for each symbol
   - Create LiveContractManager instances
   - Generate continuous series (front/back)
3. **Strategy Initialization**: Calls `_build_and_warm_strategies` to:
   - Create WFALiveFutureStrategy instances for each lag configuration
   - Seed price buffers with historical data
   - Initialize z-score charts and renderers
4. **State Persistence**: Persists initial contract state to store
5. **Daily Date Initialization**: Sets up last processed dates for roll handling
6. **Handler Installation**: Sets up roll handling and daily bar monitoring

#### Run Phase (`run`)
1. **Daily Bar Subscription**: Starts 5-minute bar polling
2. **Main Loop**: Waits for stop signal (Ctrl-C or SIGTERM)
3. **Logging**: Informational message about system operation

## 3. Strategy (`src/strategies/live/future/strategy.py`)

### Class: `WFALiveFutureStrategy`
Composed mixins providing specific functionality:

- **Core**: Basic strategy attributes and reconciliation
- **Bars**: Handles 5-minute bar processing
- **EntryExecution**: Manages position entry via TWAP
- **ExitExecution**: Manages position exit via TWAP
- **Emergency**: Emergency position closing
- **Recovery**: State recovery and reconciliation
- **Seeding**: Initial data seeding
- **WFALiveStrategyBase**: Base live strategy functionality

#### Initialization
Delegates to base class which sets up:
- Configuration, store, executor, adapter
- Strategy identifiers and exchange information
- TwapExecutor callback setup

## 4. Position Opening Flow

### Signal Generation (in `core.py` mixin)
1. **Daily Bar Processing** (`_DailyBarMixin.on_5min_bar`):
   - Called when new 5-minute bar arrives
   - Updates strategy with new bar data
   - Checks for signal generation conditions

2. **Signal Calculation** (in strategy core):
   - Calculates z-score based on price series
   - Compares against entry/exit thresholds
   - Generates LONG/SHORT/FLAT signals when conditions met

3. **Signal Persistence**:
   - Signal saved to StateStore with 'executing' status
   - Position sizing calculated based on:
     - `total_notional` = qty × price
     - `n_slices` = min(ceil(total_notional / twap_notional_per_slice), twap_n_slices)

### TWAP Execution (in `entry_execution.py` mixin)
1. **Immediate Scheduling** (`_do_enter_tranche`):
   - Called immediately after signal generation
   - Calls `_execute_twap_entry` with:
     - Target quantity
     - Limit price (if configured)
     - Twap parameters (duration, slice count)

2. **TwapExecutor Interaction**:
   - Adds TWAP order to execution queue
   - Sets up completion callback (`_on_twap_complete`)

3. **Slice Execution** (in `TwapExecutor`):
   - Fires one slice per 5-minute bar via `tick_one()`
   - Each slice: submits IB order for portion of total quantity
   - Tracks filled quantity and remaining slices

4. **Completion Handling**:
   - When all slices filled: calls `_on_twap_complete`
   - Updates strategy state: marks signal as 'filled'
   - Stores executed trade details in StateStore

### Order Submission
- Uses IBAdapter to place orders:
  - Market or limit orders based on configuration
  - Proper contract routing via LiveContractManager
  - Order tracking and status monitoring

## 5. Position Closing Flow

### Exit Signal Generation
1. **Same Mechanism as Entry**:
   - Z-score crosses exit threshold (typically 0)
   - Generates FLAT signal when position should be closed

2. **Immediate Action**:
   - Calls `_do_exit_all` in exit_execution mixin
   - Immediately schedules TWAP exit via `_execute_twap_exit`

### TWAP Exit Execution
1. **Similar to Entry**:
   - Calculates quantity to close (entire position)
   - Determines TWAP slice parameters
   - Schedules exit order slices

2. **Special Considerations**:
   - Uses opposite order action (SELL for LONG, BUY for SHORT)
   - May use different price limits or urgency
   - Same slice-by-slice execution via TwapExecutor

### Position Verification
- After TWAP completion: strategy verifies position is flat
- Any residual position may trigger emergency procedures

## 6. Contract Rolling

### Roll Detection
1. **Daily Bar Check** (`_DailyBarMixin`):
   - Compares current date with last roll date
   - Checks LiveContractManager for roll signals

2. **Roll Event Handling**:
   - When front-month contract changes:
     - Calls strategy's `on_roll_event` method
     - Passes old symbol, new symbol, and leg information

### Roll Processing (in strategy)
1. **Position Management**:
   - May close positions in expiring contract
   - Opens equivalent positions in new contract
   - Maintains same net exposure

2. **State Updates**:
   - Updates LiveContractManager with new front contract
   - Persists new contract state to StateStore
   - Adjusts internal price series and calculations

3. **Notification**:
   - Logs roll events for monitoring
   - May trigger data refresh for new contract

## 7. Daily Bars and TWAP Execution

### Bar Processing Loop
1. **5-Minute Bar Subscription**:
   - Orchestrator subscribes to IB real-time bars
   - Forwards bars to strategy's `on_5min_bar` method

2. **Strategy Bar Handling** (`_DailyBarMixin.on_5min_bar`):
   - Updates internal bar counters
   - Processes new bar data for all instruments
   - Triggers signal generation logic

3. **TWAP Slice Execution**:
   - Orchestrator's `TwapExecutor` receives tick signals
   - Executes one TWAP slice per 5-minute bar
   - Monitors order completion and fills

### Execution Timing
- Signals generated on daily bar close
- TWAP execution begins immediately (same bar)
- Slices spread over configured duration (default: entire bar period)
- Roll/dispatch operations triggered on new daily close

## 8. Recovery and Reconciliation

### Startup Recovery (`_reconcile` method)
1. **State Restoration**:
   - Loads β/μ/σ parameters from StateStore
   - Restores open position information
   - Clears stale TWAP state records

2. **Signal Reconciliation**:
   - Identifies signals marked 'executing' in database
   - Re-fires TWAP execution for incomplete signals
   - Ensures no positions left in limbo after restart

### Error Handling
1. **Connection Issues**:
   - Watchdog detects fatal IB disconnections
   - Triggers graceful shutdown via SystemExit

2. **Execution Errors**:
   - Unexpected exceptions caught in orchestrator
   - Logged with stack trace before shutdown
   - Attempts orchestrator shutdown in finally block

3. **Emergency Procedures**:
   - Manual or automatic position flattening
   - Used during system shutdown or critical errors

## Data Flow Summary

1. **Market Data**: IB → LiveContractManager → Continuous Series → Strategy
2. **Signal Generation**: Strategy (z-score) → StateStore (signal record)
3. **Order Execution**: Strategy → TwapExecutor → IBAdapter → IB
4. **Position Tracking**: IB fills → StateStore → Strategy position updates
5. **Roll Management**: Contract Managers → Orchestrator → Strategy adjustments
6. **Persistence**: All critical state saved to StateStore for recovery

## Configuration Dependencies
- `lags_cfg`: Defines asset pairs and exchanges
- `params`: Strategy parameters (z-score thresholds, TWAP settings)
- `live_cfg`: Connection details, contract specifications, monitoring paths