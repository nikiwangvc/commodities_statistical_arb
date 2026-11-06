# Blackbird Strategy Proxy — Original-Engine Backtest and Audit

**Pairs:** CSC/ZO and CT/ZO  
**Source:** `blackbird_pairs_results.zip` provided by the research team  
**Status:** Reproduction of the repository's existing statistical-arbitrage backtest engine on selected daily futures series; **not** a verified execution-level replication of dated-contract futures trading or BlackBird Asset Management's proprietary portfolio.

## 1. Research objectives

Following the instructor's assignment, this study (1) selects underlying spread data and runs the supplied backtest framework, (2) identifies discrepancies and potentially consequential assumptions, and (3) evaluates the trade signals and recommends refinements. The improvements in Section 5 are **proposals**, not experimentally validated improvements in win rate or drawdown.

## 2. Implementation and available evidence

The supplied driver `scripts/run_blackbird_pairs.py` imports and invokes the repository's existing `src.engine.backtest.single_lag.run_single_lag` rather than independently coding a new entry/exit strategy. The driver selects dated futures bars, converts quote units, passes two assets with multipliers and records contract changes. In the ZIP, `manifest.json` records the original configuration and a hash of its source file; the complete underlying engine code itself is **not included**, so an independent code-level verification of the engine's precise signal timing and fill logic is not established by this ZIP alone.

**Recorded engine parameters:** 200 in-sample bars; 50 out-of-sample bars; `johansen_filter=false` (although `johansen_cv=95` is present); entry |Z|=2; exit |Z|=0.5; stop-loss |Z|=4; $2 fee; 0.003 slippage setting; 3% risk setting; maximum hold 40 days; half-life filter enabled with 20-day rolling window and 15-day maximum half-life. The driver calls the engine with `coint_vec=[1,-1]`, `log_price=False`, `integer_qty=True`, and **$1,000,000 initial equity**. These settings describe the provided implementation, not verified private BlackBird trading rules.

The driver selects positive-price, positive-volume, eligible bars within approximately six delivery months and more than seven days before expiry. It holds a previously selected contract while available; the `CT` data have missing activation timestamps, so activation eligibility cannot be fully validated. For each pair, overlapping dates are aligned and one OHLC bar per symbol per day is passed to the engine. The engine uses **one synthetic instrument per commodity symbol**, not distinct tradable contracts for each expiry.

| Data property | CSC/ZO | CT/ZO |
|---|---:|---:|
| Aligned source dates | 785 | 813 |
| Engine equity observations | 784 | 812 |
| Date coverage | 2023-01-03–2026-04-10 | 2023-01-03–2026-04-10 |
| Contract switches — first commodity | 30 (CSC) | 14 (CT) |
| Contract switches — ZO | 16 | 16 |

## 3. Backtest results (synthetic continuous-series engine)

| Metric | CSC/ZO | CT/ZO |
|---|---:|---:|
| Total return | **−1.97%** | **+4.50%** |
| Annualized return (CAGR) | −0.64% | +1.38% |
| Annualized volatility (engine metric) | 3.60% | 4.42% |
| Sharpe ratio | −0.160 | 0.332 |
| Maximum drawdown | **−9.68%** | **−7.76%** |
| Completed trades | 6 | 12 |
| Winning trades | 4 | 9 |
| Win rate | 66.67% | 75.00% |
| Profit factor | 0.733 | 1.493 |
| Average holding period | 23.5 days | 28.25 days |

**Interpretation.** CSC/ZO loses money overall even though four of six recorded trades win: its losing trades are substantially larger. CT/ZO is positive in the simulated engine, but its low Sharpe and large drawdown relative to its gain do not provide strong evidence of robust profitability. There are too few completed trades for a reliable inference about true win rates.

The underlying summaries and trade records are in `research/blackbird_pairs_engine/{CSC_ZO,CT_ZO}/native_outputs/`. Do **not** compare these two-pair results directly with an entire CTA portfolio's reported fund-level performance: investment universe, period, leverage, risk budgeting, and execution may differ materially.

## 4. Discrepancies, assumptions, and error risks

**A. Contract rolls and non-executable prices — most consequential.** The driver passes a selected-contract OHLC sequence to a synthetic per-symbol instrument. Contract switches need actual old-contract exit and new-contract entry quotes and costs, which this model does not independently verify. An audit comparing the inclusive trade intervals in `trades.csv` with contract-switch dates in `contract_changes.csv` finds **5 of 6 CSC/ZO trades** and **6 of 12 CT/ZO trades** spanning at least one selected-contract change. These counts are exposure flags, **not proof that the trade P&L is wrong by a specific amount**. A roll on entry/exit dates may need closer timing review.

**B. Johansen filter is disabled in the supplied configuration.** `johansen_cv=95` does not mean the entry filter is applied when `johansen_filter=false`. A separate 99% Johansen-filter experiment previously yielding no trades is therefore not a like-for-like replication of this configuration and must not be substituted for its results.

**C. Contract selection is an added modeling convention.** The driver employs a defined six-month look-ahead, expiry screen and prior-contract preference. Different reasonable selections produce different continuous series and therefore potentially different signals and P&L. CT activation timestamps are absent, limiting independent eligibility checks.

**D. Signal and fill timing require engine-code review.** The ZIP records the engine call and resulting fills, but does not contain the full implementation of `run_single_lag` or its strategy. An independent audit should check whether signals are computed only from available historical observations and whether the assumed bar execution timestamp and price are available after signal formation. The existence of fills in `nt_fills.csv` is not evidence of actual broker executions.

**E. Cost, sizing and economic comparability.** The engine uses configured fees/slippage and integer quantities, but actual exchange/broker costs, bid-ask spreads, liquidity, margin, contract-specific specifications and daily risk target should be tested separately. A two-spread experiment is not the BlackBird portfolio described in public materials (which uses wider diversification and discretionary fundamental information).

**F. Prior research-proxy estimates are not matched experiments.** Previously circulated independent-proxy CSC/ZO and CT/ZO returns differ from the original-engine results. Because strategy filters, hedge weighting, fill modeling and roll assumptions are not reconciled in the supplied package, the difference is a **replication discrepancy to investigate**, not evidence that one estimate is correct.

## 5. Signal validation and proposed refinements

1. **Dated-contract execution replay (highest priority).** Preserve old/new actual contract IDs on each roll; price exits and entries separately; charge both-leg execution costs. Reject any roll whose contract quotes cannot be reconstructed without look-ahead or interpolation. Compare executed P&L and signals to the synthetic-engine output.
2. **Controlled signal sensitivity.** Holding the aligned sample and execution model fixed, compare the documented baseline against `johansen_filter=true` (95% and 99% clearly separated), rolling hedge-ratio stability tests, and alternate half-life limits. Report eligible windows and trade counts, not only returns.
3. **Avoid look-ahead.** Estimate Johansen parameters, hedge ratios, mean and standard deviation using only pre-trade observations. Validate the exact timestamp of signals and orders in the underlying strategy code.
4. **Liquidity and risk management.** Apply contract-specific tick/multiplier validation, bid-ask spread estimates, rollover liquidity requirements, position concentration limits and explicit per-spread downside-risk caps. Test a 7.5% portfolio volatility target only when the full multi-pair portfolio is available; do not silently apply it to these two pairs.
5. **Fundamental signal overlay.** If appropriate historically timestamped USDA/COT or supply-demand data can be obtained, test an as-of-date filter without using revised or future information. Report the loss of eligible observations and any impact on turnover, win rate and drawdown.

**Evaluation plan:** For each modification, use the same out-of-sample dates, report returns, Sharpe, maximum drawdown, number of trades, win rate, turnover and cost sensitivity. Do not select parameters solely by the best in-sample Sharpe. Improvements are **not yet empirically demonstrated** in this submission.

## 6. Conclusion

Both selected pairs were successfully processed by the repository's original backtest engine, resulting in six CSC/ZO and twelve CT/ZO completed synthetic-series trades. The results are −1.97% and +4.50% total return, respectively. However, a large fraction of trades overlap contract switches, and the implementation does not model expiry-specific execution. Accordingly, the figures should be presented as **diagnostic synthetic-futures backtest outcomes**, not validated tradable BlackBird strategy performance. Next validation must prioritize expiry-specific rollover execution, followed by like-for-like signal sensitivity and transaction-cost stress tests.

### Artifacts / reproducibility

- `scripts/run_blackbird_pairs.py`: driver and data-selection logic.
- `research/blackbird_pairs_engine/manifest.json`: parameter snapshot, hashes, dates, multipliers and roll counts.
- `research/blackbird_pairs_engine/*/native_summary.json`: native engine summary and warning.
- `research/blackbird_pairs_engine/*/native_outputs/metrics.csv`, `trades.csv`, `nt_fills.csv`, `nt_positions.csv`, `timeseries.csv`: metrics, completed trades, simulated orders, positions, and equity series.
- `research/blackbird_pairs_engine/*/contract_changes.csv`: per-date selected contract IDs and switch flags.
- `performance_comparison.csv` and `trade_roll_exposure.csv`: review tables generated from the provided results.

**Reproducibility limitation:** This archive does not include the original dated input `.csv.gz` files or the complete repository engine source. Reproducing the full engine run requires the project repository, its compatible environment, and original datasets.
