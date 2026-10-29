Next week:
Main Goal: Shift from research scripts to a production-ready "Trading System" with institutional-grade data accuracy.
- Infrastructure: Migrating to Nautilus Trader to fix margin accounting issues and enable unified backtesting/live execution across IBKR and Hyperliquid.
- Data Integrity: Rebuilding the price normalization engine. Solving the "Front/Back" month roll logic to ensure back-adjusted prices match TradingView benchmarks.
- Universe Expansion: Scaling the ingestion pipeline to scan a broader asset list (Grains, Softs, Energy) to find the top 15–20 cointegrated pairs.
- Signal Refinement: Integrating COT (Commitment of Traders) as a "Quantamental Veto" to avoid crowded trades. Optimizing entry/exit timing using a PineScript-based technical model.
- Risk Management: Implementing Volatility-Adjusted Sizing. Using Z-score intensity and ATR to dynamically calculate position sizes while protecting a 10% Max Drawdown limit.