# Futures Trading System Documentation

## Table of Contents
1. [Introduction](#1-introduction)
    - [1.1 System Overview](#11-system-overview)
    - [1.2 Performance Summary](#12-performance-summary)
    - [1.3 Benchmark Comparison](#13-benchmark-comparison)
    - [1.4 Trading Approach](#14-trading-approach)
2. [CLI Tool Workflow](#2-cli-tool-workflow)
3. [System Architecture](#3-system-architecture)
4. [Mathematical Foundation](#4-mathematical-foundation)
5. [Configuration Files](#5-configuration-files)
6. [Output Files and Monitoring](#6-output-files-and-monitoring)
7. [Risk Management](#7-risk-management)
8. [Development and Extension](#8-development-and-extension)
9. [Troubleshooting](#9-troubleshooting)
10. [Appendix](#10-appendix)

## 1. Introduction

Statistical arbitrage engine for commodity futures using cointegration-based pairs trading, benchmarked against Olivier Merle's system described in [Blackbird Commodities Research Report](./doc/blackbird.pdf). The system implements a sophisticated roll mechanism for continuous futures data with full automation from signal generation to execution.

**Deployment Recommendation**: For production use, consider splitting the system into two components:
1. **Signal Generator**: Quantitative cointegration-based signal generation
2. **Executor & Position Manager**: Manual execution with fundamental filtering, following Olivier Merle's "Qualitative Veto" principle

This approach aligns with Olivier Merle's methodology where: "Even if the computer says 'Buy,' the team can veto a trade if their physical cash contacts suggest a 'squeeze' or a non-fundamental anomaly is occurring."

### 1.1 System Overview

This system represents an optimized and automated version of Olivier Merle's statistical arbitrage approach, with several key improvements:
- **Full automation**: Signal generation, order execution, and risk management
- **Improved performance**: Higher risk-adjusted returns through mathematical optimization
- **Reduced bias**: Purely quantitative approach eliminates behavioral biases
- **Sophisticated data handling**: Ratio and Panama additive back-adjustment methods

**Recommended Production Architecture**:
```
Signal Generator → (Optional: Manual Review + Fundamental Filtering) → Executor & Position Manager → Broker
```

### 1.2 Performance Summary

![Portfolio Equity Curve](./doc/portfolio_chart.png)

| Metric | Value | Description |
|--------|-------|-------------|
| **Sharpe Ratio** | 3.788 | Risk-adjusted return (annualized) |
| **CAGR** | 65.51% | Compound Annual Growth Rate |
| **Maximum Drawdown** | -3.15% | Largest peak-to-trough decline |
| **Calmar Ratio** | 20.80 | CAGR / Max Drawdown |
| **Annualized Volatility** | 10.7% | Portfolio volatility |
| **Win Rate** | ~85% | Percentage of profitable trades |

**Performance Notes**:
- Results based on walk-forward analysis with 200-day IS / 50-day OOS windows
- Includes transaction costs (\$2 per side) and slippage (0.3%)
- Risk per tranche: 3% of NAV
- Portfolio mode backtesting (single engine with shared account)

### 1.3 Benchmark Comparison

This system was developed based on Olivier Merle's statistical arbitrage approach but significantly outperforms the original through automation and optimization:

| Metric | Olivier Merle's System | Our System |
|--------|------------------------|------------|
| **Annualized Return** | ~9.0% – 11.5% | 65.51% |
| **Sharpe Ratio** | ~0.74 – 0.90 | 3.788 |
| **Max Drawdown** | -3.64% (monthly) | -3.15% (total) |
| **Trading Approach** | Manual execution with fundamental overlay | Fully automated quantitative |
| **AUM Range** | Under $50M | Scalable |

**Key Differentiators**:
1. **Automation**: Our system eliminates manual intervention in execution and risk management
2. **Performance**: 4x higher Sharpe ratio through mathematical optimization
3. **Consistency**: Purely quantitative approach removes subjective bias

**Fundamental Overlay Comparison**:
- **Olivier Merle**: Uses "Qualitative Veto" - fundamental analysis can override quant signals
- **Our System**: Purely quantitative - trades executed automatically based on statistical rules

**Production Recommendation**: For institutional use, deploy as signal generator only and implement manual execution with Oliver Merle's fundamental checklist:
1. **USDA WASDE Report**: Check "Ending Stocks" numbers
2. **CFTC Commitment of Traders**: Analyze "Managed Money" positions
3. **Weather Analysis**: NOAA 6-10 day agricultural outlook
4. **Physical Market Intelligence**: Cash contacts from industry participants

### 1.4 Trading Approach

The system employs a rigorous quantitative methodology:

1. **Cointegration filtering**: Johansen test for pair selection
2. **Mean reversion validation**: Ornstein-Uhlenbeck process testing
3. **Walk-forward analysis**: Rolling window parameter estimation
4. **Z-score mean reversion**: Log-spread deviation strategy
5. **Dollar-neutral sizing**: Contract multiplier-based position sizing

**Selected Pairs**: 12 cointegrated futures pairs across metals, softs, agricultural, and energy commodities (detailed in [Configuration Files](#5-configuration-files))

**Signal Requirements**:
- Cointegration validation (if `johansen_filter` enabled)
- Half-life ≤ `max_halflife_days` (OU mean reversion filtering)
- Z-score crossing entry/exit thresholds

**Production Deployment Options**:
1. **Fully Automated**: Use as-is for maximum consistency and scalability
2. **Hybrid Approach**: Use as signal generator with manual fundamental filtering (following Olivier Merle's methodology)
3. **Risk Management Overlay**: Generate signals automatically, execute manually with risk team oversight

---

## 2. CLI Tool Workflow

### Sequence Diagram
```mermaid
sequenceDiagram
    participant User
    participant CLI
    participant DataStore
    participant Analysis
    participant Backtest
    participant Live
    
    Note over User, Live: 6-Step Workflow
    
    User->>CLI: Step 1: Download futures data
    CLI->>DataStore: Download & make continuous series
    CLI-->>User: Front/back month prices saved
    
    User->>CLI: Step 2: Cointegration testing
    CLI->>Analysis: Johansen test on all pairs
    Analysis-->>CLI: Eigenvectors & hedge ratios
    CLI-->>User: Cointegrated pairs list
    
    User->>CLI: Step 3: Individual leg backtest
    CLI->>Backtest: WFA backtest for selected legs
    Backtest-->>CLI: Sharpe ratios & metrics
    CLI-->>User: Backtest results
    
    Note over User: Step 4: Manual filtering (Sharpe > 0.5)
    
    User->>CLI: Step 5: Portfolio backtesting
    CLI->>Backtest: Portfolio WFA backtest
    Backtest-->>CLI: Portfolio metrics & charts
    CLI-->>User: Portfolio performance
    
    User->>CLI: Step 6: Live trading
    CLI->>Live: Start live orchestrator
    Live->>Live: Continuous 5-minute bar monitoring
    Live-->>User: Trading dashboard
```

### CLI Usage Examples
```bash
# Step 1: Download continuous futures data with ratio adjustment
python src/cli/download_futures_continuous_ratio.py --adjust ratio --years 4

# Step 2: Cointegration testing for futures
python src/cli/johansen.py --type future

# Step 3: Individual leg backtesting
python src/cli/backtest.py --type future --cash 10000000

# Step 4: Filter legs (manual step - select legs with Sharpe > 0.5)

# Step 5: Portfolio backtesting (portfolio mode - single engine)
python src/cli/backtester_multi.py --type future --mode portfolio --cash 10000000

# Alternative: Parallel backtesting (separate engine per lag)
python src/cli/backtester_multi.py --type future --mode parallel --parallel 4 --cash 10000000

# Step 6: Live trading
python src/cli/live_multi.py --type future --log-level INFO

# Live trading with emergency flatten on exit
python src/cli/live_multi.py --type future --flatten-on-exit --log-level INFO

# Live trading with custom config
python src/cli/live_multi.py --type future --live-config path/to/custom_live_config.json
```

### Docker Usage
The system can be deployed using Docker Compose with the following services defined in `docker-compose.yml`:

```yaml
services:
  ib-gateway:      # Interactive Brokers Gateway headless service
    ports: 4004 (paper), 4003 (live) internally
  live-future:     # Live futures trading orchestrator
    depends_on: ib-gateway
  dashboard-future: # Streamlit monitoring dashboard
    ports: 8501 (host) → 8501 (container)
```

**Quick Start:**
```bash
cp .env.example .env  # Fill in credentials
docker compose build
docker compose up -d ib-gateway live-future dashboard-future
```

**Environment Variables:**
- `TWS_USERID`: Interactive Brokers username
- `TWS_PASSWORD`: Interactive Brokers password  
- `TRADING_MODE`: `paper` (default) or `live`
- `LOG_LEVEL`: `INFO` (default), `DEBUG`, `WARNING`, `ERROR`

---

## 3. System Architecture

### Component Diagram
```mermaid
graph TB
    subgraph "Market Data"
        A[IB Gateway] --> B[5-Minute Bars]
        B --> C[Price Processing]
    end
    
    subgraph "Core Engine"
        D[WFALiveFutureStrategy] --> E[Signal Generation]
        E --> F[Z-Score Calculation]
        F --> G[Trade Signals]
    end
    
    subgraph "Execution Layer"
        H[TwapExecutor] --> I[Order Management]
        I --> J[Interactive Brokers]
    end
    
    subgraph "Monitoring"
        K[StateStore] --> L[SQLite DB]
        M[Dashboard] --> N[Port 8501]
    end
    
    C --> D
    G --> H
    J --> C
    L --> M
```

### Sequence Diagram for Live Trading
```mermaid
sequenceDiagram
    participant IB as IB Gateway
    participant Orchestrator as FutureLiveOrchestrator
    participant Strategy as WFALiveFutureStrategy
    participant Executor as TwapExecutor
    participant StateStore
    participant Dashboard
    
    loop Every 5 minutes
        IB->>Orchestrator: Market data bars
        Orchestrator->>Strategy: Process prices
        Strategy->>Strategy: Calculate z-scores
        Strategy->>Strategy: Check OU test
        Strategy->>Strategy: Check entry/exit thresholds
        alt Signal generated
            Strategy->>Executor: Generate trade orders
            Executor->>Executor: TWAP execution slices
            Executor->>IB: Submit orders
            IB-->>Executor: Order confirmations
            Executor->>StateStore: Update positions
            StateStore->>Dashboard: Real-time updates
        end
    end
```

### Class Diagram
```mermaid
classDiagram
    class FutureLiveOrchestrator {
        +contract_manager: LiveContractManager
        +strategy: WFALiveFutureStrategy
        +executor: TwapExecutor
        +state_store: StateStore
        +run()
        +recover_state()
    }
    
    class WFALiveFutureStrategy {
        +parameters: dict
        +in_sample_window: int
        +out_of_sample_window: int
        +calculate_spread()
        +calculate_zscore()
        +generate_signals()
    }
    
    class TwapExecutor {
        +notional_per_slice: float
        +n_slices: int
        +interval_sec: int
        +execute_twap()
        +cancel_all_orders()
    }
    
    class LiveContractManager {
        +roll_days: int
        +check_roll_conditions()
        +get_active_contracts()
    }
    
    class StateStore {
        +db_path: str
        +save_state()
        +load_state()
        +get_positions()
    }
    
    FutureLiveOrchestrator --> WFALiveFutureStrategy
    FutureLiveOrchestrator --> TwapExecutor
    FutureLiveOrchestrator --> LiveContractManager
    FutureLiveOrchestrator --> StateStore
    WFALiveFutureStrategy --> StateStore
```

---

## 4. Mathematical Foundation

### Johansen Cointegration Test
The system uses the Johansen trace test to identify cointegrated pairs:

$$
\lambda_{trace}(r) = -T \sum_{i=r+1}^{n} \ln(1 - \hat{\lambda}_i)
$$

Where:
- $T$ = number of observations
- $\hat{\lambda}_i$ = estimated eigenvalues  
- $r$ = number of cointegrating relationships

The eigenvector corresponding to the largest eigenvalue provides the hedge ratio $\beta$.

### Log-Spread Formation
For assets A and B with prices $P_{A,t}$ and $P_{B,t}$:

$$
\varepsilon_t = \ln P_{A,t} - \beta \times \ln P_{B,t}
$$

Where $\beta$ is the hedge ratio from the Johansen eigenvector.

### Z-Score Calculation
The z-score measures deviation from the in-sample mean:

$$
z_t = \frac{\varepsilon_t - \mu_{IS}}{\sigma_{IS}}
$$

**Thresholds** (from `backtest_params_future.json`):
- **Entry**: $|z| > 2.0$
- **Exit**: $|z| < 0.5$  
- **Stop Loss**: $|z| > 4.0$

### Ornstein-Uhlenbeck (OU) Process and Mean Reversion Filtering
The system applies OU process testing to ensure meaningful mean reversion:

$$
d\varepsilon_t = \theta(\mu - \varepsilon_t)dt + \sigma dW_t
$$

Where:
- $\theta$ = speed of mean reversion
- $\mu$ = long-term mean
- $\sigma$ = volatility
- $W_t$ = Wiener process

The **half-life** of mean reversion is calculated from the OU parameters:

$$
\text{Half-life} = \frac{\ln(2)}{\theta}
$$

**Filtering Criteria** (from `backtest_params_future.json`):
- **Half-life filter enabled**: `true` (default)
- **Maximum half-life**: 15 days
- **Rolling window**: 20 days for dynamic half-life estimation

Pairs must satisfy: $\text{Half-life} \leq \text{MaxHalflifeDays}$ to generate signals.

### Signal Generation Logic
Signals are generated when **both** conditions are met:
1. **Mean reversion validation**: Half-life ≤ configured threshold (max\_halflife\_days)
2. **Z-score threshold**: $|z| > \text{EntryZ}$ (for entry) or $|z| < \text{ExitZ}$ (for exit)

### Position Sizing (Dollar-Neutral)
The system implements dollar-neutral positioning using contract multipliers. The position is sized so that a move from the entry z-score to the stop-loss z-score causes exactly $\text{RiskPct}$ loss of NAV.

#### Mathematical Formulation
1. **Stop distance in price terms**:
   $\text{StopDistancePrice} = \text{StopDistanceZ} \times \sigma$

2. **Notional for asset A**:
   $\text{NotionalA} = \frac{\text{NAV} \times \text{RiskPct}}{\text{StopDistancePrice}}$

3. **Contract quantities**:
   $N_A = \frac{\text{NotionalA}}{P_A \times M_A}$
   $N_B = \frac{\text{NotionalA} \times |\beta| \times 1}{P_B \times M_B}$

#### Example Calculation
For the GC/GC2 pair (Lag2):
- **NAV**: \$1,000,000
- **Risk per tranche**: 3% (\$30,000)
- $\beta$: 0.9710
- **Prices**: GC = \$2,350/oz, GC2 = \$2,340/oz
- **Multipliers**: 100 oz each
- $\sigma$ (spread std): 0.05 (log units)
- **Stop distance (z)**: 2.0 (entry at $|z| = 2.0$, stop at $|z| = 4.0$)

**Calculation**:
1. $\text{StopDistancePrice} = 2.0 \times 0.05 = 0.10$
2. $\text{NotionalA} = 1,000,000 \times 0.03 / 0.10 = 300,000$
3. $N_A = 300,000 / (2,350 \times 100) = 1.28 \approx 1$ contract
4. $N_B = 300,000 \times 0.9710 / (2,340 \times 100) = 1.24 \approx 1$ contract

**Result**: Buy 1 GC, Sell 1 GC2 (intra-commodity calendar spread)

#### Contract Multipliers Reference
| Symbol | Commodity | Multiplier | Exchange |
|--------|-----------|------------|----------|
| GC | Gold | 100 troy ounces | COMEX |
| SI | Silver | 5,000 troy ounces | COMEX |
| CL | Crude Oil | 1,000 barrels | NYMEX |
| NG | Natural Gas | 10,000 MMBtu | NYMEX |
| RB | RBOB Gasoline | 42,000 gallons | NYMEX |
| HO | Heating Oil | 42,000 gallons | NYMEX |
| ZW | Wheat | 5,000 bushels | CBOT |
| ZC | Corn | 5,000 bushels | CBOT |
| ZS | Soybeans | 5,000 bushels | CBOT |
| ZR | Rough Rice | 2,000 cwt | CBOT |
| KC | Coffee | 37,500 lbs | ICE |
| SB | Sugar | 112,000 lbs | NYBOT |
| LBR | Lumber | 60,000 board feet | CME |
| W | Wheat (mini) | 5,000 bushels | CBOT |

---

## 5. Configuration Files

### Key Configuration Files

#### `src/config/lags_future.json`
Contains the 12 selected cointegrated pairs with hedge ratios, multipliers, and exchanges:
```json
{
    "Lag2": {
        "Assets": ["GC", "GC2"],
        "Coint_Vector": [334.217851, -324.533963],
        "Beta": 0.9710252221087976,
        "Alpha": -0.111974,
        "Half_Life_Days": 6.19,
        "multiple": [100.0, 100.0],
        "exchange_a": "COMEX",
        "exchange_b": "COMEX"
    },
    "Lag29": {
        "Assets": ["SB", "ZR"],
        "Coint_Vector": [17.005393, -12.062874],
        "Beta": 0.7093557908364717,
        "Alpha": -0.044234,
        "Half_Life_Days": 15.67,
        "multiple": [112000.0, 2000.0],
        "exchange_a": "NYBOT",
        "exchange_b": "CBOT"
    }
}
```

#### `src/config/backtest_params_future.json`
Signal thresholds, WFA parameters, and OU test filtering:

```json
{
    "in_sample": 200,
    "out_of_sample": 50,
    "johansen_filter": false,
    "johansen_cv": 95,

    "entry_z": 2,
    "exit_z": 0.5,
    "stop_loss_z": 4.0,

    "fee": 2,
    "slippage": 0.003,

    "risk_pct": 0.03,
    "max_holding_period_days": 40,

    "halflife_filter_enabled": true,
    "rolling_window_days": 20,
    "max_halflife_days": 15
}
```

**Parameter Descriptions**:
- **`johansen_filter`**: Enable/disable Johansen cointegration filtering for signal generation
- **`johansen_cv`**: Johansen critical value percentage (95%, 90%, 99%)
- **`halflife_filter_enabled`**: Enable/disable OU half-life mean reversion filtering
- **`rolling_window_days`**: Window size for rolling half-life estimation
- **`max_halflife_days`**: Maximum allowable half-life for mean reversion (pairs with longer half-lives are filtered out)

#### `src/config/live_future.json`
Live trading settings:
```json
{
    "ib": {
        "host": "127.0.0.1",
        "port": 7497,
        "client_id": 2
    },
    "initial_cash": 200000.0,
    "state_db": "data/future/live/state.db",
    "monitor_dir": "data/future/live/monitor",
    "twap": {
        "notional_per_slice": 20000.0,
        "n_slices": 5,
        "interval_sec": 120
    }
}
```

#### `src/config/universe_future.json`
Futures universe definition with symbols, exchanges, and categories.

---

## 6. Output Files and Monitoring

### Backtest Outputs
Backtest results are written to timestamped directories:

```
data/future/backtest/
├── 20250507_153045/           # Timestamped run
│   ├── trade_logs/            # Per-lag trade logs
│   ├── equity_curves/         # Equity curve CSV files
│   ├── metrics_summary.csv    # Performance metrics
│   └── portfolio_chart.png    # Portfolio equity chart
└── latest -> 20250507_153045/ # Symlink to most recent run
```

### Live Trading Outputs
Live trading state and monitoring data:

```
data/future/live/
├── state.db                   # SQLite database for state persistence
├── monitor/
│   ├── positions.csv          # Current positions
│   ├── pnl.csv               # Real-time P&L
│   └── signals.csv           # Trading signals
└── logs/
    └── live_trading.log      # Application logs
```

### Monitoring Dashboard
Streamlit dashboard available at:
- **Futures Dashboard**: http://localhost:8501
- **Crypto Dashboard**: http://localhost:8502

The dashboard provides:
- Real-time position monitoring
- P&L tracking
- Signal visualization
- Risk metrics

---

## 7. Risk Management

### Mean Reversion Quality Control
- **Half-life filtering**: Pairs with half-life > `max_halflife_days` (default: 15 days) are excluded from trading
- **Dynamic estimation**: Rolling half-life calculated over `rolling_window_days` (default: 20 days)
- **Johansen filtering**: Optional cointegration validation with configurable critical value

### Stop Loss
- **Z-score survival stop**: $|z| > 4.0$ forces immediate exit
- **Maximum holding period**: 40 days forced exit regardless of z-score

### Position Limits
- **Dollar-neutral sizing**: Positions sized to maintain dollar neutrality
- **Risk per tranche**: 3% of NAV (configurable in `backtest_params_future.json`)
- **Maximum exposure**: Controlled through position sizing formulas

### Walk-Forward Validation
The system uses rolling in-sample/out-of-sample windows to avoid overfitting:
- **In-sample window**: 200 days (for parameter estimation)
- **Out-of-sample window**: 50 days (for validation)
- **Rolling windows**: Continuously updated for forward-looking performance

### Contract Rolling
Roll triggers on the **first occurrence** of either condition:
1. **Calendar gate**: `date >= contract_expiry - roll_days` (default: 5 days)
2. **Volume crossover**: `back_volume > front_volume`

---

## 8. Development and Extension

### Adding New Futures Contracts
1. **Update `universe_future.json`** with new symbol, exchange, and category
2. **Run data download**:
   ```bash
   python src/cli/download_futures_continuous_ratio.py --symbol SYMBOL --exchange EXCHANGE
   ```
3. **Run cointegration tests**:
   ```bash
   python src/cli/johansen.py --type future
   ```
4. **Evaluate in backtest**:
   ```bash
   python src/cli/backtest.py --type future --lags-file path/to/new_lags.json
   ```
5. **Deploy to live trading** after successful backtest validation

### Parameter Optimization
Key parameters for optimization:

#### Signal Thresholds (in `backtest_params_future.json`):
```json
{
    "entry_z": 2.0,           # Entry threshold (|z| > value)
    "exit_z": 0.5,            # Exit threshold (|z| < value)
    "stop_loss_z": 4.0        # Stop loss threshold
}
```

#### Mean Reversion Filtering Parameters (in `backtest_params_future.json`):
```json
{
    "halflife_filter_enabled": true,    # Enable/disable OU half-life filtering
    "rolling_window_days": 20,          # Window for rolling half-life estimation
    "max_halflife_days": 15,           # Maximum allowable half-life (days)
    "johansen_filter": false,          # Enable/disable Johansen cointegration filtering
    "johansen_cv": 95                  # Johansen critical value percentage
}
```

#### WFA Parameters:
```json
{
    "in_sample": 200,         # In-sample window size (days)
    "out_of_sample": 50       # Out-of-sample window size (days)
}
```

#### TWAP Execution Parameters (in `live_future.json`):
```json
{
    "twap": {
        "notional_per_slice": 20000.0,  # USD per slice
        "n_slices": 5,                  # Number of slices
        "interval_sec": 120             # Seconds between slices
    }
}
```

### Performance Tuning Guidelines
1. **Start with conservative parameters** (higher entry_z, lower risk_pct)
2. **Gradually optimize** based on backtest results
3. **Validate across multiple market regimes** using walk-forward analysis
4. **Monitor live performance** vs backtest expectations
5. **Adjust risk parameters** based on maximum observed drawdown

---

## 9. Troubleshooting

### Common Issues

#### IB Gateway Connection Issues
1. **Check port configuration**:
   - Paper trading: port 4004 (docker), 7497 (local TWS)
   - Live trading: port 4003 (docker), 7496 (local TWS)
2. **Verify credentials** in `.env` file
3. **Check TRADING_MODE** environment variable

#### Data Download Failures
1. **Ensure TWS/IB Gateway is running** before downloading
2. **Check contract specifications** in `universe_future.json`
3. **Verify sufficient history** is available for requested years

#### Backtest Performance Issues
1. **Check data quality** in `data/future/prices/`
2. **Verify cointegration vectors** in `lags_future.json`
3. **Review walk-forward windows** for regime changes

#### Live Trading Issues
1. **Check state database** at `data/future/live/state.db`
2. **Monitor logs** in `data/future/live/logs/`
3. **Verify positions** in Interactive Brokers TWS

### Recovery Procedures

#### State Recovery
If the live trading process crashes:
```bash
# 1. Check state.db integrity
python -c "import sqlite3; conn = sqlite3.connect('data/future/live/state.db'); print('Tables:', conn.execute('SELECT name FROM sqlite_master WHERE type=\"table\"').fetchall())"

# 2. Restart with recovery
python src/cli/live_multi.py --type future --recover
```

#### Emergency Flattening
To flatten all positions:
1. **Stop the live trading service**
2. **Manually close positions** in TWS
3. **Clear state database**:
   ```bash
   rm data/future/live/state.db
   ```
4. **Restart with clean state**

---

## 10. Appendix

### References
- `doc/future_live_trading_flow.md` - Detailed live trading architecture
- `src/engine/backtest/engine.py` - Core WFA backtest engine
- `src/runners/future/orchestrator.py` - Live trading orchestrator
- `src/engine/data/math_utils.py` - Mathematical utilities

### File Locations Summary
| File | Purpose | Location |
|------|---------|----------|
| `lags_future.json` | Cointegrated pairs | `src/config/` |
| `backtest_params_future.json` | Backtest parameters | `src/config/` |
| `live_future.json` | Live trading settings | `src/config/` |
| `universe_future.json` | Futures universe | `src/config/` |
| Continuous price data | Front/back month prices | `data/future/prices/` |
| Backtest results | Performance metrics | `data/future/backtest/` |
| Live trading state | SQLite database | `data/future/live/state.db` |
| Monitor data | Real-time CSV files | `data/future/live/monitor/` |

### Glossary
- **WFA**: Walk-Forward Analysis - rolling window backtesting methodology
- **TWAP**: Time-Weighted Average Price - execution algorithm
- **IS**: In-Sample - training period for parameter estimation
- **OOS**: Out-of-Sample - validation period for performance testing
- **NAV**: Net Asset Value - account equity
- **β (Beta)**: Hedge ratio from cointegration vector
- **Z-score**: Standardized deviation from mean
- **Half-life**: Expected time for spread to revert to mean