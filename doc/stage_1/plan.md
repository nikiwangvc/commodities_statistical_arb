# Project Proposal: Quantamental StatArb Engine

### Overview
This engine is a Commodity Trading Advisor (CTA) program specializing in relative value (spreads). It utilizes a "Quantamental" approach, combining high-fidelity statistical modeling with physical market data (USDA, COT) to target **7.5% annualized volatility**.

### Development Roadmap

The current iteration represents the ***Minimum Viable Product (MVP)*** for the Statistical Arbitrage system. It establishes the core mathematical foundation for cointegration and signal generation. This architecture is designed for scalability, with modular "plug-and-play" capabilities for future feature sets.



### Timeline
Total : 2-3 weeks.

* **Phase 1** : 1 week. We will select pairs list that have chance of statistics arbitrage.
* **Phase 2-5** : 2-3 weeks. Implement backtester and backtest. We will get profitable strategies.



---
### Phase 1: Universe Selection (The Quantitative Filter)
* **Goal:** Identify cointegrated commodity pairs/baskets (Calendar, Cross-Product, or Location spreads).
* **Data Resource:** **Yahoo FInance**
* **Price Timeframe:** Daily OHLC.
* **Lookback Period:** 1–2 years (to capture full seasonal agricultural/energy cycles).
* **Core Math:** **Johansen Cointegration Test**.
    * Trace Statistic: $\lambda_{trace}(r) = -T \sum_{i=r+1}^{n} \ln(1-\hat{\lambda}_i)$
* **Output:** Tradable Universe Matrix (p-value < 0.01).
---

### Phase 2: Signal Formation (The Residual & Z-Score)
* **Goal:** Define the "Stretched Signal" where the spread deviates from economic equilibrium.
* **Data Resource:** **Yahoo Finance** (historical futures).
* **Price Timeframe:** Hourly (for precision) or Daily Close.
* **Lookback Period:** Rolling 60–90 day window.
* **Core Math:** 1.  **Spread:** `Spread_t = Price_{A,t} - (beta * Price_{B,t})`
    2.  **Z-Score:** `Z_t = (epsilon_t - mu_epsilon) / sigma_epsilon`
* **Output:** Entry trigger when `|Z_t| >= 2.0`.
---

### Phase 3: Qualitative Overlay (The "Quantamental" Veto)
* **Goal:** Ensure the math matches "reality on the ground" (Supply/Demand/Sentiment).
* **Data Resource:** **USDA Quick Stats API** (WASDE reports) and **Financial Modeling Prep** (COT API).
* **Frequency:** Weekly (aligning with report releases).
* **Core Math:** **Sentiment Percentile Rank**.
    * `COT_{Rank} = (Current_Net - Min(Net_{3Y})) / (Max(Net_{3Y}) - Min(Net_{3Y}))`
* **Logic:** Veto trade if COT Net Long > 90th percentile (Crowded Trade) or USDA Ending Stocks are at critical lows.
---

### Phase 4: Timing & Duration Analysis (The Half-Life)
* **Goal:** Verify the snap-back speed aligns with the 2–6 week holding target.
* **Data Resource:** Same as Phase 2.
* **Core Math:** **Ornstein-Uhlenbeck (OU) Process**.
    * Regress $\Delta \epsilon_t = \alpha + \theta \epsilon_{t-1} + \eta_t$
    * **Half-Life ($\lambda$):** $\lambda = \frac{-\ln(2)}{\theta}$
* **Criteria:** Enter only if $10 \text{ days} \leq \lambda \leq 30 \text{ days}$.
---

### Phase 5: Backtest & Validation (The Safety Stage)
* **Goal:** Mitigate "Look-ahead bias" and "Overfitting."
* **Methodology:** **Walk-Forward Optimization (WFO)**.
    * **In-Sample (Train):** 12 months (Optimize $\beta$ and Z-thresholds).
    * **Out-of-Sample (Test):** 3 months (Validate performance).
    * **Step:** Advance the window by 3 months; repeat for a total of 5–10 years of history.
* **Required Metric:** **Sharpe Ratio > 1.2** and **Max Drawdown < 10%** across all out-of-sample segments.
---


### Summary of Success Metrics

| Metric | Target Value | Data Source |
| :--- | :--- | :--- |
| **Annualized Volatility** | 7.5% | ATR / Rolling Std Dev |
| **Asset Diversity** | 15–20 Uncorrelated Spreads | Grains, Softs, Energies |
| **Mean Reversion Confidence** | Johansen Test p < 0.01 | Daily Adjusted Futures |
| **Holding Period** | 14 to 45 Days | OU Process Result |
| **Backtest Period** | 5–10 Years | Walk-Forward Protocol |


$x^2 + y^2 = z^2$