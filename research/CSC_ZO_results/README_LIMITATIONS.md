# CSC/ZO research proxy (not a tradeable futures performance report)

This script uses original repository configuration from `src/config/backtest_params_future.json`.
WFA training/test window: 200/50; entry 2, exit 0.5, stop 4.0.
Signals computed on a causal roll-neutral log index. Entries/exits execute at the following available daily open.

**Critical qualification:** Source quote audit shows missing same-day old-contract quotes for 29/31 CSC rolls and 16/16 ZO rolls. The proxy assumes old contracts can be disposed of at their **last observed close** and assumes zero overnight PnL at roll switches, which cannot be verified as live executable. Results are conditional illustrations, NOT reliable realized returns, Sharpe or drawdown. It also does not implement the original NautilusTrader fill simulator exactly.

Additional choices: max gross notional 2x equity; daily OHLC next-open approximation; cost $2/contract/side plus 0.003 of notional/side as a scenario; integer quantities; Johansen re-estimated on each flat IS/OOS boundary with deferred update if in position. Half-life screened by 20-bar spread AR regression.

To finish a defensible native contract-level backtest, obtain both old and new same-day quotes (or actual dated trade/fill prices), model real contract-specific settlements, execution times, futures margin, roll fees, and check timestamp availability and rule parity.
