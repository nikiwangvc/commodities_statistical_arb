# **Weekly Report: Quantamental StatArb Engine**

**Summary:** Established the system baseline for the Quantamental Statistical Arbitrage strategy, successfully replicating the benchmarks from the Blackbird research report.

## **Key Achievements**
* **Data Infrastructure:** Developed a robust futures price downloader for Interactive Brokers (IB). Successfully ingested and cleaned 3 years of historical data for **36 high-liquidity assets**.
* **Statistical Screening:** Integrated the **Johansen Cointegration Test** into the universe selection pipeline. Identified **8 tradable commodity pairs** with high mean-reversion probability.
* **Backtest Engine:** Completed a custom Python-based batch backtester specifically optimized for multi-leg spread trading.

## **Baseline Performance Metrics**
*Initial testing demonstrates 100% historical accuracy in mean reversion, though focus is now shifting toward optimizing the Max Drawdown (MDD) vs. Annualized Return (APY).*

| Asset Class | 3-Year Total Return | Annualized (APY) | Max Drawdown (MDD) | Win Rate |
| :--- | :--- | :--- | :--- | :--- |
| **Commodity Futures** | 51% | 15% | **9%** | 100% |
| **Crypto Spreads** | 56% | 15% | **14%** | 100% |

## **Strategic Pivot & Insights**
While the current win rate is exceptional, our secondary optimization phase will prioritize **capital preservation (MDD reduction)** and **yield consistency** over hit rate. In Statistical Arbitrage, the tail-end risk of a "broken" cointegration is a higher priority than winning trade frequency.
