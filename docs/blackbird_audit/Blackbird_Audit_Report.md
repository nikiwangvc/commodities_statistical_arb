# Blackbird Proxy Strategy: Replication, Audit and Refinement

> Scope clarification (2 November 2026): This is supplementary work on Nour's Blackbird proxy implementation. Pu Chen's individual research task remains the crude-oil AR-HMM/PredI paper: shortcomings, improvements and backtesting. The experiments in this report do not reproduce that paper.

Research date: 30 October 2026, New York. Project: Columbia IEOR 4511 / p010. Prepared for Pu Chen's review; not sent to the sponsor.

## 1. Decision and scope

**The published performance has not been independently replicated. The supplied material does not contain the exact price files, run artifacts or consistent configuration needed for a like-for-like reproduction.** This is a finding about reproducibility, not evidence that the sponsor's real strategy cannot work.

An independent implementation of the described Johansen / log-spread / half-life / z-score approach was run on an auditable subset of the supplied data. The six spreads are first-versus-second and first-versus-third listed contracts in US corn, cocoa and cotton. They are different from the sponsor's current 12-pair configuration. Their performance must not be described as a direct replication or refutation of the sponsor's 37.05% or 65.51% CAGR.

The initial physical-contract diagnostic returned -2.77% CAGR with -14.94% drawdown, but capacity analysis found impossible implied fills. A subsequent shared-volume-budget scenario returned -1.90% CAGR / -8.78% drawdown for baseline sizing and -0.45% / -2.16% with lower risk. None reproduces the sponsor's high reported return; different data and execution assumptions prevent direct comparison. Drawdown reduction mainly reflects lower risk, not additional alpha. A cost-aware entry filter improved the uncapped full-period diagnostic but failed to improve holdout win rate. **No added signal met the predefined validation acceptance rule.**

### Objective coverage

| Sponsor objective | Work delivered | Remaining boundary |
| --- | --- | --- |
| Find spread data, replicate and compare | Full CSV quality audit; normalized contract-month panel; independent physical-contract method replication; original engine launch attempted | Exact sponsor-run comparison remains blocked by missing original inputs and engine dependency. Different-universe results are not treated as comparable |
| Identify errors, weaknesses and assumptions | 14 prioritized findings with source locations, isolated-source proofs, data evidence and fixes | Slippage's native fill impact, actual rejection frequency and live behavior need the pinned engine and fills |
| Validate and refine signals | Seven variants; chronological development/validation/holdout; cost stress; trade-level ledger; uncertainty checks | No proven win-rate improvement; fundamental overlays require additional timestamped data |

## 2. Dataset and instrument validation

The sponsor-supplied `full_new_data.csv` contains 543,991 rows, 53 commodity roots and 422 generic tickers. Dated observations span 2020-01-01 to 2026-04-10. Its content resembles Bloomberg workbook exports; vendor provenance and licensing were not independently authenticated. It is not a new independent vendor download.

| Check | Result |
| --- | --- |
| Rows without dates | 38,460 |
| Rows without usable delivery month | 97,196 |
| Nonpositive price rows | 20,138 |
| Duplicate dated generic keys | 0 |
| Selected positive-price rows with dates and delivery months | 44,790 |
| Conflicting same-date physical prices in selected sample | 0 |

CL generic ranks 1-11 have no usable dates; the valid dated CL rows are rank 12. Energy rows lack delivery-month metadata. No dates were guessed from row positions, and energy was excluded from the physical-contract experiment. HO/XB prices around 200/170 appear consistent with cents/gallon; a verified conversion is required before feeding an engine that expects dollars/gallon. That inference was not used to repair these series.

### Executed data choice

| CSV root | Contract | Effective USD P&L per one quoted price unit | Verification |
| --- | --- | --- | --- |
| C | CBOT corn | $50 | 5,000 bushels times $0.01/cent |
| CC | ICE US cocoa | $10 | 10 tonnes times $1/tonne |
| CT | ICE US cotton | $500 | 50,000 pounds times $0.01/cent |

Delivery month, rather than the changing one-/two-digit Bloomberg year label, identifies the physical contract. No missing settlement price was interpolated or carried forward to invent an execution. Generic prices are used for signal history; P&L uses the actual contracts owned. The generic calendar therefore still has seasonal and maturity-composition changes that must be tested in a larger study. A rank-1/rank-3 spread is not counted as independent diversification from rank-1/rank-2 in the same commodity.

Metadata coverage screening was retrospective and the universe is small; survivorship and vendor-quality limitations remain. Common calendar ends on 20 February 2026, before the live-monitoring period in the email. The 35-day entry and 20-day exit buffers before the delivery month are conservative research guards, not a complete exchange notice/expiry calendar.

### Suitable sources for the exact follow-up

- Best source for exact reproduction: the sponsor's original per-contract IB data vault plus archived roll-event table, unchanged config and raw fill/equity exports.
- Independent corn and CME energy verification: CME DataMine individual-contract settlement/OHLCV files and contract metadata. A licensed entitlement or institutional access is needed; no subscription was purchased.
- Independent cocoa/cotton verification: ICE contract settlement/volume/notice data, or the Nasdaq Data Link ICE settlement feed. Coverage, fields and entitlement must be confirmed before ordering.
- IBKR is suitable for recent cross-checks, but its documented expired-futures retention excludes data older than two years after expiration. A fresh IB download is not a reliable replacement for an archived five-year contract vault.

## 3. Replication protocol

The independent implementation preserves the main published method: 200 prior observations for estimation, 50-observation model updates, Johansen two-variable log-price relation, 20-observation rolling half-life below 15, entry on reversal through +/-2, exit toward +/-0.5, absolute-z stop at 4, and maximum holding period 40 calendar days. Hedge parameters remain frozen while a position is open. Baseline reproduces the original absolute-beta convention; the stability overlay rejects negative estimated betas.

Training excludes the signal day's observation. A signal formed at close t can execute no earlier than close t+1. This is a delayed settlement/last-price research fill with explicit costs, not a guarantee of execution at that settlement. Daily bars cannot establish executable bid/ask spread, intraday stop price or simultaneous leg availability. End-of-sample liquidation includes fees. All observed physical-contract runs had zero missing held-price marks, zero outstanding positions and zero mark-only terminal liquidations.

The ledger uses signed integer quantities times the raw physical price change times the verified point value. Both legs pay $2 per contract per side plus 30 basis points of notional per leg per side, matching the README's stated 0.3% as a deliberate stress convention. It is not an empirical liquidity estimate. Separate 0/5/10/60bp runs retain commission. No collateral interest, funding, exchange margin schedule, limit-lock execution or market-impact model is included. Margin feasibility must be established before deployment.

Initial NAV is $10 million. Baseline uses nominal 3% stop-risk sizing; risk overlays use 0.5% with entry-time gross and per-commodity budgets of 3x and 1x NAV. Price moves and fill delays can move observed exposure above its entry budget; these are not hard intraday limits. Baseline maximum observed gross/NAV was 9.13x, versus 1.14x for the risk overlay. Maximum baseline executed-contract quantity/daily-volume ratio was 3122.22%; no participation cap or volume-dependent impact is modeled.

Johansen det_order=0 and one lagged difference are implemented with NumPy residual covariance algebra and standard two-variable trace critical values. The implementation was checked against an independent SciPy generalized-eigenvalue calculation and a synthetic cointegrated process. It was **not** compared against an installed statsmodels version. Calendar-time CAGR and observation-based annualized Sharpe/volatility are reported separately. Sample calendars can contain zero-return holiday marks; Sharpe comparability is limited.

Development: 2022. Validation: 2023-2024. Holdout: 1 January 2025 to 20 February 2026. Every evaluation starts flat and can train on earlier observations. Protocol was written by the runner before results were computed, but was not externally registered or independently blinded. Selection required at least ten validation trades, positive validation Sharpe, and drawdown no worse than the contract baseline, then highest Sharpe. No variant passed. All variants remain visible; the best full-sample number is not substituted for validation selection.

## 4. Measured performance

### Execution-feasibility follow-up: capacity constraints

After inspecting the original seven-variant matrix, we found that some uncapped orders exceeded recorded daily volume. The following is a **post-audit execution scenario on already inspected history**, not a new blinded alpha test. It fixes a shared 1% physical-contract/day volume budget across all sleeves, for entries and exits together, and requires each leg's daily volume to exceed 1,000 contracts. Signal-day volume sizes the order; execution-day capacity can cancel an entry or postpone an exit. There is no parameter search or signal refit in this follow-up. Delayed exits can breach a nominal 40-day holding deadline, which is execution risk rather than silently assuming immediate liquidity.

| Period | Capacity scenario | CAGR | Max DD | Trades | Win rate | Cancelled/deferred events |
| --- | --- | --- | --- | --- | --- | --- |
| full_oos | capacity_baseline | -1.90% | -8.78% | 8 | 12.50% | 12 |
| full_oos | capacity_risk_overlay | -0.45% | -2.16% | 15 | 40.00% | 4 |
| holdout | capacity_baseline | -2.05% | -2.33% | 4 | 0.00% | 1 |
| holdout | capacity_risk_overlay | -0.29% | -0.49% | 5 | 20.00% | 0 |

![Post-audit shared-capacity equity and drawdown](capacity_feasibility.png)

Every completed capacity-scenario entry and exit respects the shared contract/day budget, and no terminal mark-only liquidation was needed. The daily-volume condition is still not a realistic synchronized bid/ask, queue, impact or intraday fill model. These results do not establish implementable alpha, and the small trade counts preclude a reliable win-rate claim. The original signal-selection outcome remains unchanged: no added signal passed validation.

### Initial uncapped diagnostics: 3 January 2022 to 20 February 2026

| Variant | CAGR | Max DD | Sharpe | Trades | Win rate |
| --- | --- | --- | --- | --- | --- |
| contract_baseline | -2.77% | -14.94% | -0.527 | 25 | 40.00% |
| risk_overlay | -0.39% | -2.30% | -0.477 | 25 | 40.00% |
| risk_plus_cointegration | -0.04% | -0.27% | -0.214 | 1 | 0.00% |
| risk_plus_stability | -0.40% | -2.45% | -0.613 | 17 | 35.29% |
| risk_plus_cost_filter | 0.33% | -0.72% | 0.734 | 14 | 57.14% |
| combined | 0.00% | 0.00% | 0.000 | 0 | n/a |

![Independent full-period equity and drawdown](equity_and_drawdown.png)

The cost-filter result is exploratory. It has 14 completed trades, and its Wilson 95% win-rate interval is approximately 32.6%-78.6%. Treating 57.1% as a stable improved win rate would overstate the evidence. The full-period baseline's 40.0% interval is approximately 23.4%-59.3%; the intervals overlap substantially.

### Validation: 2023-2024

| Variant | CAGR | Max DD | Sharpe | Trades | Win rate |
| --- | --- | --- | --- | --- | --- |
| contract_baseline | -5.67% | -14.08% | -1.128 | 13 | 46.15% |
| risk_overlay | -0.75% | -2.07% | -0.948 | 13 | 46.15% |
| risk_plus_cointegration | -0.08% | -0.27% | -0.308 | 1 | 0.00% |
| risk_plus_stability | -0.70% | -2.10% | -1.177 | 10 | 40.00% |
| risk_plus_cost_filter | 0.07% | -0.73% | 0.170 | 7 | 71.43% |
| combined | 0.00% | 0.00% | 0.000 | 0 | n/a |

The cost filter's seven validation trades do not satisfy the minimum-count rule, despite its positive validation result. Cointegration and combined filters mostly prevent trading. Flat NAV with no trades is not evidence of superior strategy performance.

### Holdout: 1 January 2025 to 20 February 2026

| Variant | CAGR | Max DD | Sharpe | Trades | Win rate |
| --- | --- | --- | --- | --- | --- |
| contract_baseline | 0.10% | -3.01% | 0.046 | 6 | 33.33% |
| risk_overlay | 0.06% | -0.49% | 0.116 | 6 | 33.33% |
| risk_plus_cointegration | 0.00% | 0.00% | 0.000 | 0 | n/a |
| risk_plus_stability | -0.04% | -0.16% | -0.242 | 1 | 0.00% |
| risk_plus_cost_filter | 0.03% | -0.40% | 0.060 | 5 | 20.00% |
| combined | 0.00% | 0.00% | 0.000 | 0 | n/a |

Holdout baseline and risk overlay each have only six trades: 33.3% observed win rate with a Wilson 95% interval of approximately 9.7%-70.0%. The cost filter has five trades and 20.0% wins. There is no credible claim that it improves holdout win rate. Daily paired moving-block bootstrap comparisons (ten-observation blocks, 2,000 replicates, seed 4511) are exploratory and saved in `exploratory_bootstrap.csv`; they do not correct for all research choices or commodity overlap.

### Cost pressure

![Holdout execution-cost sensitivity](cost_sensitivity.png)

At zero slippage but still paying commission, baseline holdout CAGR is approximately 3.73%; at 10bp it is 2.50%; at 30bp it is 0.10%; at 60bp it is -3.45%. Costs materially change the conclusion. Market-specific bid/ask and impact calibration is more useful than optimizing a signal against one arbitrary cost constant.

### Generic-rank diagnostic

| Period | CAGR | Max DD | Trades | Win rate |
| --- | --- | --- | --- | --- |
| development | -8.41% | -16.19% | 19 | 36.84% |
| validation | -6.39% | -18.26% | 29 | 48.28% |
| holdout | 3.99% | -5.59% | 16 | 37.50% |
| full_oos | -3.69% | -23.99% | 63 | 44.44% |

This diagnostic books changes in a generic rank as if the rank were one owned instrument. It is intentionally non-executable, not a backtest to deploy. Differences from the physical model also include delivery/roll entry restrictions and holding the actual old contract until exit, so the gap is not a clean estimate of roll bias alone. The toy roll proof isolates the mechanical issue: replacing an unchanged $100 contract with an unchanged $110 contract generates no owned-contract profit, while a naive generic-price difference invents profit.

## 5. Prioritized audit findings

### A01 / P0: Reproducibility blocker

Original 12 configured pairs cannot be reconstructed from the supplied panel. Native engine not installed; source data/future/prices and result artifacts absent.

Evidence: `data_audit.json; original_engine_attempt.log`.

Recommendation: Obtain the exact source dataset, commit, lockfile and run manifest before an exact comparison.

### A02 / P0: Confirmed algebraic inconsistency

README CAGR 65.51%, Sharpe 3.788 and annual volatility 10.7% cannot all follow repository zero-RF 252-day definitions on one NAV series.

Evidence: `README.md; src/analysis/metrics.py; proofs.json/readme_metric_coherence`.

Recommendation: Regenerate every reported metric from a single timestamped NAV series; disclose period and annualization.

### A03 / P0: Confirmed isolated-source proof

Trade extractor uses whole-account equity changes for each spread; -$10 on one spread and +$60 elsewhere is reported as +$50 for that spread.

Evidence: `statsArb-main/src/engine/backtest/trade_extractor.py:8`.

Recommendation: Build per-strategy trade P&L from fills, quantities, multipliers and fees; reconcile totals to account NAV.

### A04 / P0: Confirmed source behavior; occurrence depends on engine ordering

Only leg A triggers processing; cached leg B is accepted without an equal-timestamp check. A Jan 5/B Jan 2 is processed in the proof.

Evidence: `statsArb-main/src/strategies/base/lifecycle.py:97`.

Recommendation: Synchronize both legs by event/availability timestamp; do not combine stale and current closes.

### A05 / P1: Confirmed isolated-source proof

Daily portfolio equity overwrites observations by strategy iteration order; reversing two strategies changes the reported final value.

Evidence: `statsArb-main/src/engine/backtest/portfolio_runner.py:28`.

Recommendation: Record one end-of-event-batch account snapshot after all marks, fills and costs.

### A06 / P0: Confirmed source behavior; impact needs native execution logs

Internal positions and signal entries are updated immediately on order submission, before fill acknowledgement.

Evidence: `statsArb-main/src/strategies/base/position.py:33`.

Recommendation: Maintain order states; update quantities only from fills; handle rejection, partial fill and one-leg failure.

### A07 / P0: Confirmed wiring concern; native fill impact unverified

Futures select PerContractFeeModel while the slippage number is attached as an instrument maker/taker rate. No explicit slippage fill model is connected.

Evidence: `statsArb-main/src/engine/backtest/portfolio_utils.py:45`.

Recommendation: Verify fills with a pinned engine version and an A/B zero-versus-30bp test; connect an explicit fill-price or ledger cost model.

### A08 / P1: Confirmed conditional use of later data

Stitcher fallback searches for the first overlap on or after the roll date when the incoming contract lacks a roll-date price.

Evidence: `statsArb-main/src/brokers/ib/continuous/stitcher_ratio.py:59`.

Recommendation: Retain point-in-time roll schedules; prohibit future-overlap calibration; measure P&L on owned raw contracts.

### A09 / P0: Selection-bias risk, not proof of published leakage

Universe selection reads all available history; README then manually retains profitable backtests. No separate selection/test boundary is exposed in that workflow.

Evidence: `statsArb-main/src/cli/johansen.py:189; README CLI workflow`.

Recommendation: Select pairs and thresholds only inside each training/validation window; reserve a final chronological holdout.

### A10 / P0: Confirmed integration hazard, not proof IB prices are wrong

CSV corn C is not source-universe C (London cocoa); cotton CSV is cents/lb, while IB-style quantities may use dollar prices. Blind joins can produce 100x P&L errors.

Evidence: `doc/columbia/commodity_reference_v2.csv; src/config/universe_future.json`.

Recommendation: Use exchange + currency + quote unit + contract month identifiers; validate effective USD point values.

### A11 / P1: Confirmed label mismatch and risk limitation

Beta-weighted sizing is not generally dollar neutral, and a log-spread stop is not an exact cash loss cap after integer rounding, gaps and costs.

Evidence: `statsArb-main/src/engine/data/math_utils.py:39`.

Recommendation: Report beta neutrality and net/gross exposure separately; enforce portfolio and commodity limits plus stress losses.

### A12 / P1: Version and evidence mismatch

Stage report, README and portfolio PDF give different pairs, risk settings, CAGR, drawdowns and win rates. PDF states monthly DD and financing provisions not established in the inspected backtest path.

Evidence: `doc/stage_2/report_result.md; README.md; doc/Portfolio Strategy Performance Report.pdf`.

Recommendation: Attach each claim to one code/data/config snapshot and distinguish planned controls from implemented controls.

### A13 / P1: Statistical evidence limitation

Many quoted 100% pair win rates come from 1-6 trades. The independent physical-contract experiment has only 25 completed trades in four years.

Evidence: `Portfolio PDF pair table; results/experiment_summary.csv`.

Recommendation: Show sample counts, uncertainty and net P&L; evaluate missed opportunities as well as selected trades.

### A14 / P0: Confirmed capacity failure in unconstrained independent diagnostic

Some uncapped simulated orders exceed the entire recorded daily volume; the largest single leg is over 31 times that volume. This invalidates a guaranteed-fill interpretation.

Evidence: `results/participation_diagnostic.csv`.

Recommendation: Apply shared per-contract/day capacity, cancel/defer unfillable orders, and calibrate intraday impact before calling a result executable.

The README coherence check is exact under the repository's own definitions: daily mean return = Sharpe times annual volatility / 252. Jensen's inequality bounds the corresponding 252-day CAGR by (1 + daily mean)^252 - 1, approximately **49.93%**, below the stated 65.51%. This establishes a period/definition/figure inconsistency; it does not identify which underlying number is correct.

The three performance versions remain unresolved:

| Artifact | Reported CAGR | Reported maximum drawdown | Other material setting |
| --- | --- | --- | --- |
| Stage-2 report | 15% | 9% | 8 commodity pairs; 100% win rate |
| README | 65.51% | 3.15% | 12 pairs; 3% entry risk; about 85% win rate |
| Portfolio performance PDF | 37.05% | 11.02% | 5% entry risk; 14 candidate pairs, with 15-lag wording elsewhere |

The monthly drawdown limit in the PDF is not the same statistic as portfolio maximum peak-to-trough drawdown. No claim is made that a monthly reset makes total drawdown impossible. The problem is the missing run/config/implementation link.

## 6. Signals and refinements: what was learned

The following signal comparisons use the initial uncapped matrix. Their economic interpretation is provisional because of the capacity failures above; they remain visible to avoid hiding unfavorable or non-executable tests.

| Refinement | Hypothesis | Test result | Decision |
| --- | --- | --- | --- |
| Lower risk and aggregate/commodity budgets | Reduce concentration and stop-loss cash exposure | Full-period DD falls from 14.94% to 2.30%; win rate stays 40% | Keep as risk architecture, not as alpha evidence |
| Johansen rank filter | Avoid trading weak or individually stationary relations | Almost all signals disappear; one full-period trade | Do not claim success from inactivity; inspect rank/model specification and diversify before tuning |
| Beta/volatility stability and valid AR half-life | Avoid relation changes and unstable spread estimates | Full-period CAGR -0.40%; no robust improvement | Not supported in this sample |
| Expected reversion profit versus round-trip cost | Reject economically tiny spread opportunities | Full-period CAGR +0.33%, but five holdout trades and lower holdout win rate | Promising economic rationale; unvalidated signal improvement |
| Combined filters | Trade only with all confirmations | No completed trades | Over-restrictive in this universe; not recommended |

Additional proposals are deliberately not presented as measured improvements:

- Delivery-month-conditioned seasonality and fixed-maturity-distance curves: use training-only seasonal distributions and comparable contract structures, rather than assume rank-1/rank-2 has constant economic meaning. Obtain at least several more complete annual cycles.
- COT positioning and USDA inventory/news vetoes: join on actual publication timestamp and release lag, preserve historical revisions, and test whether they add value beyond price-only controls. The current CSV contains none of these features.
- Climate/weather and HMM regime filters: use the prior crude-oil HMM literature as a candidate method after the baseline is reconciled. Estimate and select states only from past data; compare at equal risk and cost. No HMM reproduction is claimed in this deliverable.
- Execution quality: obtain synchronized bid/ask or intraday data, add a participation cap, simulate partial fills and one-leg risk, and calibrate commodity-specific costs. Daily settlement volume is not a fill guarantee.
- Portfolio safety: stress correlated same-commodity spreads, notice/expiry events, limit moves and margin calls. A nominal 3% single-trade stop is not a guaranteed portfolio loss bound.

## 7. Exact reproduction and paper-trading checks still required

The native CLI was attempted and stopped at `ModuleNotFoundError: nautilus_trader`. Dependency retrieval was attempted but network name resolution prevented installation. Available NumPy/Pandas/SciPy/Matplotlib in the existing 4004 environment were used instead. No broker session was started, no credentials were read, and no orders or messages were sent. The dashboard and expiring transfer link could not be retrieved from this execution environment; local sponsor files were used. No live paper fill, account balance or live performance was validated.

The sponsor follow-up checklist is concrete:

- Identify the intended target report (15%, 37.05% or 65.51%), and provide its exact code commit, Python/engine versions, dependency lockfile, full JSON configs, capital/risk/fee settings and command line.
- Provide the matching per-contract OHLCV, quote currency/unit, multiplier, timestamps/timezone, first-notice/last-trade dates and raw contract identifiers for every pair; include the historical roll table and any adjusted signal series separately.
- Export the matching account NAV after all daily fills/marks, all orders/fills/rejections and commissions, plus per-spread trade identifiers. Account daily P&L must reconcile to the sum of realized/unrealized trade P&L and costs.
- Provide the date ranges used for universe selection, parameter tuning and final testing; disclose every tested pair/threshold/configuration, not only retained winners.
- Provide read-only paper-trading exports and symbol mapping, including intended versus filled quantity, fill latency, partial fills, slippage and rejected trades. Reconcile these to signals from the same as-of data snapshot.

These are remaining inputs, not completed verification. The independent method experiment is complete and reproducible from the package; an exact sponsor-run replication cannot honestly be marked complete until these items are available.

## 8. Validation, files and reproduction

14 focused checks passed, including: a +70% perturbation of future prices leaving earlier NAV unchanged; independent Johansen numerical algebra; next-day entry ordering; account-to-trade P&L reconciliation; raw-contract roll economics; correct quote units and two-leg/two-side costs; and isolated execution of the original attribution, stale-leg, equity-aggregation and pre-fill-state methods. These tests do not constitute a native Nautilus integration test.

No physical-accounting run had a missing held-contract price, residual open position, or ledger discrepancy above one cent. The capacity follow-up deliberately cancels or defers orders that fail its execution budget; these events are counted rather than treated as fills. Inspect `results/experiment_summary.csv`, `capacity_summary.csv`, `capacity_participation.csv`, each run's `trades.csv` / `equity.csv` / `model_estimates.csv` / `entry_decisions.csv`, `proofs.json`, `verification.log`, `audit_findings.csv`, `data_coverage.csv`, `cost_sensitivity.csv`, and `participation_diagnostic.csv`. The original input and code hashes are recorded in the manifest. The research files are separate from the sponsor's source files; no trading configuration was deployed.

Use Python 3.12 with NumPy, Pandas, SciPy and Matplotlib. The bundled environment record captures the versions actually used. From the package root:

```powershell
python -m pip install -r audit_workspace/requirements-audit.txt
python audit_workspace/run_all.py
```

The original private research package contains the sponsor-supplied CSV and source excerpts. This documentation-only copy contains the report and figures; reproduction-file references elsewhere refer to that separate research package.

## 9. Primary references checked on 30 October 2026

- [ICE cocoa specifications](https://www.ice.com/products/7/Cocoa-Futures)
- [ICE cotton specifications](https://www.ice.com/products/254/Cotton-No-2-Futures)
- [CME grain contract fact card](https://www.cmegroup.com/trading/agricultural/files/grain-and-oilseed-futures-options-fact-card.pdf)
- [CME DataMine](https://www.cmegroup.com/datamine.html)
- [CME settlement access and availability](https://www.cmegroup.com/articles/faqs/access-to-cme-group-settlement-data-faq.html)
- [ICE historical and daily reporting](https://www.ice.com/report-center)
- [Nasdaq Data Link ICE settlement feed](https://data.nasdaq.com/databases/MWIS)
- [IBKR historical data limitations](https://www.interactivebrokers.com/docs/tws-api/doc/md/market-data-limitations)
- [Statsmodels Johansen API](https://www.statsmodels.org/stable/generated/statsmodels.tsa.vector_ar.vecm.coint_johansen.html)
- [Statsmodels Johansen source](https://www.statsmodels.org/stable/_modules/statsmodels/tsa/vector_ar/vecm.html#coint_johansen)
- [NautilusTrader bar execution](https://nautilustrader.io/docs/nightly/concepts/backtesting/bar-execution/)
- [NautilusTrader behavioral models](https://nautilustrader.io/docs/latest/concepts/behavioral_models/)
