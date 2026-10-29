# Quantamental StatArb Engine

**Objective:** Transition from a "Research Script" to a "Trading System" with a verified, back-adjusted data feed and a production-ready engine.


## 1. Universe Expansion & Statistical Screening
* **Core Problem:** A 5-pair universe is too small to achieve the 7.5% target volatility with diversification.
* **Action:** Expand the data ingestion pipeline to a "Big Data" ticker list. We will run automated cointegration filters across a wider array of Grains, Energies, and Softs to identify the top 15–20 high-probability trading pairs.

## 2. Precision Data Alignment (Back-Adjusting)
* **Core Problem:** Existing "Front/Back" month continuous price series show discrepancies against benchmark sources (TradingView), leading to "ghost" signals.
* **Action:** Rebuild the **price normalization engine** to handle roll-logic and back-adjustments correctly. This is the foundation of the system; without high-fidelity data, statistical cointegration (Johansen Test) is invalid.

## 3. Signal Optimization
* **Core Problem:** Entry/Exit levels are currently static, and signals lack "real-world" fundamental confirmation.
* **Action:** * **Optimization:** Fine-tune entry thresholds beyond simple standard deviation.
    * **Quantamental Filter:** Integrate the **COT (Commitment of Traders) Rank** as a "Veto" layer to avoid crowded trades and falling knives.
    * **Technical Entry/Exit time:** Develop entry model based base signal with pinescript.

## 4. Dynamic Risk & Position Sizing
* **Core Problem:** Fixed sizing does not account for the varying volatility of different commodity spreads.
* **Action:** Implement a **Volatility-Adjusted Sizing** model. Position sizes will be dynamically calculated based on Z-score intensity, individual leg ATR (Average True Range), and hard stop-loss constraints to protect the 10% Max Drawdown limit.

## 5. Infrastructure Migration (Nautilus Trader)
* **Core Problem:** Current *Backtrader* setup fails to accurately model cross-exchange margin and multi-asset execution (IBKR Futures vs. Hyperliquid Crypto).
* **Action:** Transition the engine to **Nautilus Trader**. This ensures a unified codebase for both high-fidelity backtesting and live production, providing correct margin accounting and sub-second execution sync between venues.
Backtest must be walk-forward, beta must calculate and trade






