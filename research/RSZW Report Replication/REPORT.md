> **Preserved baseline:** this report describes the original gold-method entry. The latest entry-only revision is documented in [ENTRY_REVISION_REPORT.md](ENTRY_REVISION_REPORT.md); its original stop remains unchanged.

# RSZW Report Replication: RS/ZW Backtest and Reference Comparison

Completed: November 6, 2026. Repository branch: `data`.

**The fixed-rule experiment completed three spread trades under each cost scenario. Total return was +5.10% with commissions only and +2.28% with an additional 30 basis points of cost per leg-side. These are synthetic continuous-price research results, not verified executable returns or evidence of a reliable trading edge.**

## 1. Performance

Evaluation period: November 20, 2023–April 10, 2026. The sample contains 585 common weekday evaluation observations and 199 preceding warm-up observations. Initial capital is USD 10,000,000 in an account with only RS/ZW active.

| Metric | Commission-only baseline | Additional 30bp cost scenario |
|---|---:|---:|
| Total return | 5.10% | 2.28% |
| Calendar CAGR | 2.11% | 0.95% |
| Maximum drawdown | -6.09% | -6.86% |
| Sharpe ratio, 252 observations/year and zero risk-free rate | 0.326 | 0.166 |
| Completed spread trades | 3 | 3 |
| Winning trades | 3 | 2 |
| Win rate | 100.00% | 66.67% |
| Final equity, USD | 10,510,475.77 | 10,227,693.53 |
| Fees and scenario costs, USD translated at each fill | 13,992.00 | 293,056.62 |
| Maximum daily gross notional / equity | 2.121 | 2.134 |

Both scenarios end with no open positions. The additional 30bp is a cash cost applied to the notional of each filled leg on entry and exit. It is actually deducted, but it is an assumed cost scenario rather than a measured bid–ask spread or market-impact estimate. It does not change matching prices. Costs affect equity and therefore subsequent position sizes, so the scenario is not simply a fixed deduction from baseline profit.

![Commission-only equity and drawdown](results/gold_cost_baseline/equity_drawdown.png)

![Equity and drawdown with additional 30bp costs](results/explicit_30bp_cost/equity_drawdown.png)

## 2. Completed trades

Dates below are source daily-bar labels. A source bar for day D becomes available to the engine at D+1 UTC midnight. Orders execute after their originating signal, on the next available synchronized pair of completed bars. Holding periods are calendar-day differences between the entry and exit source labels.

| Entry source date | Exit source date | Holding days | Baseline net P&L, USD at exit | Additional 30bp scenario, USD at exit |
|---|---|---:|---:|---:|
| 2024-08-07 | 2024-09-16 | 40 | 194,655.17 | 156,539.24 |
| 2026-02-24 | 2026-03-05 | 9 | 95,821.09 | -28,521.59 |
| 2026-03-10 | 2026-04-10 | 31 | 226,161.07 | 104,902.77 |

Trade P&L translates each trade's net CAD component at its exit-date exchange rate. Realized CAD balances remain in CAD after exit and continue to change in USD value. Consequently, the sum of trade P&L translated at exit differs from final account profit. The separately reported post-exit translation effect is approximately -USD 6,161.56 in the baseline and -USD 5,226.90 in the cost scenario.

## 3. Data and preparation

All market data comes from the repository's existing `data` branch. No new data was purchased or downloaded from a market-data provider.

- RS: `data/future/datasets/pdf14_databento_20261103/data/dated_contracts/RS_dated.csv.gz`.
- ZW: `data/future/new_logic_prices/ZW_corrected.csv`.
- FX: `data/future/datasets/pdf14_databento_20261103/data/fx/fred_fx_2022_to_20260410.csv`.

RS is ICE canola, quoted in CAD per metric tonne, with 20 tonnes per contract. ZW is CBOT wheat, quoted in US cents per bushel, with USD 50 per quoted point. Source-file hashes, input snapshots and the repository reference commit are recorded in the output manifests.

The RS source contains 9,264 dated-contract rows. Filtering on the existing basic research eligibility flag leaves 5,003 rows. The continuous series uses 18 contracts and contains 824 observations, with 17 contract switches.

RS construction reuses the gold-family `construct_front` builder: a five-calendar-day expiry buffer; a prior-day volume crossover within a 60-day window; and a prior overlapping-price ratio anchor no more than seven days old. Adjustment factors are carried forward, so future rolls do not revise earlier prices. Contract eligibility begins no earlier than the first observed metadata timestamp and requires prior price history.

RS and ZW are intersected on observed weekday dates. Missing prices are not interpolated, and observations are not added to match the original report's sample count. The last 199 common observations before evaluation are retained for warm-up.

## 4. Strategy and walk-forward estimation

The experiment inherits the synchronized gold research strategy and its underlying statistical and trading rules:

- A 200-observation Johansen estimation window, with a 95% cointegration threshold.
- Re-estimation every 50 observations, deferred while a position is open.
- Spread: log(RS in CAD/tonne) minus beta times log(ZW in US cents/bushel).
- Frozen beta, spread mean and sample standard deviation while holding a position.
- Entry when the z-score crosses back inside +2 or -2 toward the mean, provided it has not already passed the 0.5 exit threshold.
- Mean-reversion exit at 0.5, a four-sigma stop, and a 40-calendar-day holding limit.
- The inherited 20-observation half-life filter, 15-day maximum half-life, stop cooldown and OLS failure fallback.
- Integer, beta-weighted contract quantities with a nominal 5% stop-risk budget and the inherited USD 100 million leg-A notional ceiling.

The first estimate includes the first completed evaluation observation as observation 200, matching the gold protocol. This is not a strictly prior-only training/holdout split. The entry, exit, stop and window settings were fixed; no parameter search was performed.

Orders are fixed at signal time and submitted only after both native books have processed the next synchronized completed daily close. NautilusTrader 1.225.0 performs the matching and account updates. The synthetic 1e-6 price tick follows the gold experiment and does not represent an exchange-tick execution model. Unsubmitted terminal intents expire; open positions would be marked without forced same-observation terminal fills.

## 5. CAD/USD accounting and costs

The RS instrument settles in CAD and ZW in USD. The native multi-currency account starts with USD 10 million and CAD zero. RS prices are not relabelled as USD or multiplied by FX to manufacture a synthetic USD-denominated futures contract.

Dollar risk sizing values an RS quoted point at 20 × CADUSD. USD NAV equals native USD equity plus native CAD equity translated into USD. Realized CAD profits and losses remain in CAD; there are no automatic FX trades or daily variation-margin transfer simulations.

FRED DEXCAUS is quoted as CAD per USD, so its reciprocal supplies USD per CAD. Each observation is assumed usable after two calendar days and joined backward as-of the source date. This is an explicit research latency assumption; static FRED history does not establish actual publication times or historical data vintages.

Each filled contract-side incurs USD 2 equivalent, charged in its instrument currency. Native CAD-cent rounding causes small deviations from exactly USD 2. The second scenario additionally charges 0.003 of filled notional in that currency. Base strategy files under `src/` were not changed.

## 6. Validation

The saved-output checks passed:

- Perturbing future prices and volumes at two cutoffs leaves earlier continuous-series construction unchanged.
- Independent input hashes match the saved snapshots.
- An independent fill-based ledger reconciles all 585 daily USD equity observations to the native account; the maximum discrepancy is below USD 0.03, consistent with native currency-cent rounding.
- Official position realized P&L reconciles separately to CAD and USD ending balances.
- All submitted native orders filled; quantities are integers; both legs are synchronized; fills occur after signals; and there are no forced terminal fills.
- Each scenario contains 12 actual estimation updates, of which two pass the Johansen gate. Recomputed beta, mean and standard deviation agree with saved model records.
- An independent SciPy symmetric generalized-eigenvalue solution agrees with the Johansen eigenvalues and trace statistics. The statsmodels ComplexWarning was investigated: eigenvalue and eigenvector imaginary components are zero in every fitted window.
- Maximum order size is approximately 3.15% of recorded daily volume in the baseline and 3.10% in the cost scenario. No orders occur on zero-volume dates. Daily volume participation does not establish achievable close-price execution.

The final two-scenario output was regenerated after engineering checks; this was a reproducibility run, not an additional parameter search.

## 7. Limitations and interpretation

This is an RS/ZW extension of the gold methodology, not a claim to match the original PDF's RS/ZW performance exactly. Synthetic continuous-price P&L is not the return from actually holding and rolling dated contracts.

The experiment does not model actual old/new contract roll transactions, roll execution costs, daily futures settlement transfers, financing, FX spreads, exchange margin calls, measured impact, liquidity limits, a shared multi-pair portfolio or the report's 6% monthly portfolio drawdown gate. The nominal 5% risk budget is not a guaranteed maximum-loss limit.

Three trades are insufficient to establish a persistent edge. The next useful test is to freeze these signals and parameters, reconstruct actual dated-contract holdings and rolls, and verify quotes, execution costs, capacity and FX availability. The reported win rates should not be used as a reason to increase capital.

## 8. Reproduction and output files

See [README.md](README.md) for environment setup and the file map. From the repository root, using the dedicated environment:

```sh
.venv-rszw/bin/python "research/RSZW Report Replication/run.py" backtest --config "research/RSZW Report Replication/config.json" --output data/future/backtest/rs_zw_new_run
.venv-rszw/bin/python "research/RSZW Report Replication/run.py" validate data/future/backtest/rs_zw_new_run
```

Use a new output path; the runner refuses to overwrite an existing directory. Exact installed dependencies are recorded in `results/requirements-installed.txt`.

- [Fixed experiment protocol](config.json)
- [Scenario comparison](results/comparison.csv)
- [Independent validation](results/independent_validation.json)
- [Baseline trade ledger](results/gold_cost_baseline/completed_spread_trades.csv)
- [Additional-cost trade ledger](results/explicit_30bp_cost/completed_spread_trades.csv)

Native fills, positions, accounts and timing audits are in each scenario's `native/` directory. Input snapshots are in `results/inputs/`; contract mappings, roll events, exclusions and data hashes are in `results/data_audit/`.

## 9. Repository location

This package belongs in `research/RSZW Report Replication/` on the `data` branch. It contains research backtests, not live results.

## 10. Comparison with the original performance report

Reference: *Portfolio Strategy Final Performance Report*, dated April 23, 2026, Section 3 (page 2, RS/ZW row) and Section 4 (page 3). The document supplied by the user is identified by SHA256 in `reference_comparison.json`; it is not copied into this research package.

The package name is **RSZW Report Replication**. The instruments are **RS/ZW** (canola/wheat).

| Metric | Original RS/ZW row | Local commission-only baseline | Local additional 30bp scenario |
|---|---:|---:|---:|
| Total return | +2.60% | +5.10% | +2.28% |
| Report APY / local calendar CAGR | +1.10% | +2.11% | +0.95% |
| Sharpe | 0.51 | 0.326 | 0.166 |
| Maximum drawdown | -2.10% | -6.09% | -6.86% |
| Completed trades | 1 | 3 | 3 |
| Win rate | 100% | 100% | 66.67% |
| Average holding period | 11.0 days | 26.67 days | 26.67 days |
| Observations | 612 stated for the report's overall sample | 585 paired evaluation observations | 585 paired evaluation observations |

The report's APY convention, Sharpe sampling details, pair-level capital denominator and pair-specific calendar are not sufficiently specified to establish exact comparability. Its USD 10 million initial capital refers to the portfolio; the local experiment uses USD 10 million with only RS/ZW active. Do not compare the original portfolio's +114.71% return with this standalone pair.

**Outcome:** the local experiment does not reproduce the original trade path. A close total return in the cost scenario is not a successful replication: there are three trades instead of one, longer holding periods, lower Sharpe and larger drawdown. The higher baseline return comes with materially higher drawdown.

### Method differences and unresolved specifications

| Topic | Original report | Local implementation and implication |
|---|---|---|
| Price source and rolling | Exact archive and roll table not specified | Repository Databento dated RS bars, causal forward-ratio rolls and existing ZW continuous prices; signals may differ |
| Training/test boundary | 200-day estimation followed by 50-day trading | Gold-compatible fit includes the current completed observation; this should not be presented as a strictly prior-only holdout |
| Entry | Absolute z above 2 with signs of reversion | Inherited code enters after crossing back inside 2; the PDF wording alone does not establish equivalence |
| Stop | Four sigma of the spread return distribution | Inherited code stops on absolute spread-level z above 4; these are different mathematical definitions unless clarified |
| Take-profit | Mentioned without an explicit threshold | Repository default exit z = 0.5 |
| Half-life | No explicit half-life requirement | Inherited rolling-20 filter with a 15-day maximum |
| Cointegration settings | Johansen named, detailed specification omitted | 95% threshold, deterministic term 0 and one lagged difference; estimates use the repository's rounded vector and fallback conventions |
| Costs | Says costs, slippage and overnight financing are included, referring to configuration | Explicit commission-only and 30bp cash-cost scenarios; financing absent; no claim these match the sponsor's effective costs |
| Portfolio controls | 5% risk per trade and 6% monthly drawdown limit | Approximate 5% standalone sizing; no shared portfolio or monthly gate |
| FX and settlement | Treatment not specified | Native CAD P&L retained and translated using lagged FRED observations; no daily settlement transfer or FX execution model |

The PDF contains performance tables and a brief rules description, not executable source code. Existing repository code supplies implementation details that the document does not establish. This project inherits those details rather than claiming they were uniquely specified by the PDF.

## 11. Prioritized improvements

1. **Identify the original trade before tuning anything.** Obtain its entry/exit dates, sides, quantities, price source, roll mapping, execution prices, effective configuration and pair capital denominator. Compare that specific episode against the saved local signals and estimation windows. This would explain a one-trade versus three-trade discrepancy more directly than optimizing returns.
2. **Implement a dated-contract execution ledger.** Freeze current signals, then reconstruct actual held contracts, close/open rolls and costs. This isolates P&L construction effects from signal changes. Next, test signal sensitivity to the sponsor's roll method separately.
3. **Add a strictly prior-only estimation variant.** Fit on the 200 observations ending before the signal, keep the following 50 as the trading window and document in-position update behavior. Treat it as a separately named methodological test, not a silent change to the gold baseline.
4. **Resolve ambiguous strategy rules.** Confirm whether entry occurs above 2 or after crossing inside 2, how spread-return stop sigma is defined, the exit threshold and Johansen/half-life settings. Pre-register each sensitivity test rather than selecting whichever best matches the PDF.
5. **Strengthen costs and currency handling.** Verify FX release timing/vintages; model daily settlement cash flows, FX conversion policy, financing, actual roll commissions and realistic spread/impact assumptions. The 30bp scenario is an assumption, not measured execution quality.
6. **Test exposure and capacity.** Add clearly separated leverage, margin and participation scenarios. A fixed z-distance sizing rule can lose more than its nominal 5% budget. Validate close-price fills against available quotes and volumes.
7. **Expand independent evidence.** Use a longer untouched evaluation period or forward paper trading once rules are frozen. Three local trades and one original trade cannot establish robust win rates or support meaningful claims of superiority.

## 12. Reproduction

Use the quoted launcher commands in [README.md](README.md). This folder is designed to run directly from the `data` branch. Existing baseline and latest entry-only results are stored separately; no result is overwritten.
