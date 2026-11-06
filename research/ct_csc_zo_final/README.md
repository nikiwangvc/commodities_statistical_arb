# CSC/ZO and CT/ZO — Reproducible Backtest and Methodology Audit

## Purpose and scope

This package investigates the two commodity-futures pairs CSC/ZO and CT/ZO against the repository's *quantitative proxy* configuration. It provides reproducible pair-level backtests, scenario comparisons, and methodological audit outputs. **It is not a verified replication of Nour's original NautilusTrader backtest or of Blackbird's proprietary strategy.** The `baseline_proxy` scenario retains the earlier research proxy's contract-roll assumptions, which are not guaranteed executable. The corrected scenarios impose stricter roll checks and should not be compared to the baseline as if only one parameter changed.

## Reproducibility

Upload the package contents into the **root** of the existing `commodities_statistical_arb` repository, preserving `scripts/` and `research/` folders. Existing project files outside these paths need not be removed.

```bash
python scripts/run_ct_csc_zo_final.py
python -m pytest -q research/ct_csc_zo_final/code/test_audit.py
```

The run script reads the bundled dated-contract input files and writes `research/ct_csc_zo_final/results/`. Python dependencies: `numpy`, `pandas`; `pytest` is needed only for tests. It reads `src/config/backtest_params_future.json` when present, otherwise the bundled `config_snapshot.json`. The output `manifest.json` records configuration and input SHA-256 hashes. **For the recorded numbers, use the bundled configuration snapshot; if your repository configuration changes, results may change.**

Optional *diagnostic only*, if NautilusTrader is installed and the repository's original engine is available:

```bash
python scripts/run_ct_csc_zo_native_engine.py
```

The optional native-engine path uses a **synthetic per-symbol instrument** and cannot model expiry-specific roll fills, so its P&L is not independently validated futures P&L.

## Recorded results (re-run 2026-11-06)

| Pair | Scenario | Return | Sharpe | Max drawdown | Completed trades |
|---|---|---:|---:|---:|---:|
| CSC/ZO | Baseline research proxy | +3.83% | 0.408 | -3.63% | 5 |
| CT/ZO | Baseline research proxy | -1.42% | -0.155 | -4.77% | 3 |
| CSC/ZO | Fixed-tenor + verified-roll audit | 0.00% | N/A | 0.00% | 0 |
| CT/ZO | Fixed-tenor + verified-roll audit | -0.10% | -0.012 | -3.26% | 2 |
| Both pairs | Fixed-tenor + Johansen 95% screen | 0.00% | N/A | 0.00% | 0 |
| Both pairs | Fixed-tenor + Johansen 95% + beta stability | 0.00% | N/A | 0.00% | 0 |

A 0% result with zero trades means *flat cash*, not evidence of a profitable or risk-free strategy. `results/summary.json` is the authoritative machine-readable record. `*_equity.csv`, `*_events.csv`, and `*_windows.csv` provide the audit trail.

## Discrepancies, limitations and methodological questions

1. **Cointegration screen.** The repository's `johansen_filter` is `false`, even though a Johansen confidence threshold of 95% is configured. A confidence threshold alone does not turn filtering on. The audit evaluates 95% filtering as a separate scenario rather than silently rewriting the baseline.
2. **Hedge ratio sign.** The earlier baseline uses an absolute-value hedge coefficient. Corrected scenarios retain the signed Johansen/OLS hedge coefficient, since an absolute value can change the intended spread direction. This changes more than a cosmetic parameter.
3. **Futures expiry/rolls.** Original contract-selection logic can leave missing same-day old-contract quotes at roll events. The baseline's proxy treatment cannot establish executable P&L. Audited scenarios require a verifiable roll while a position is open or prevent such entries; fixed-tenor selection is itself a sensitivity assumption.
4. **Liquidity/capacity.** Dated-contract volume is sometimes thin, so large notional exposure can exceed realistic market participation. This package reports diagnostic participation but does not reconstruct exchange order-book fills.
5. **Execution.** Daily OHLC bars, next-observed-open fills, a flat fee, and a notional-based slippage approximation do not reproduce real bid/ask spreads, market impact, margin, or intraday stop execution.
6. **External benchmark.** Nour's live monitor is not a complete historical trade ledger for these pairs. Any externally quoted pair-level returns must be sourced and aligned on sample dates, capital, execution, and risk rules before claiming replication accuracy.
7. **Coverage.** The supplied data span 2023-01-03 to 2026-04-10 for the baseline common dates, not a full 5–10 year sample. Historical point-in-time COT/USDA filters and full portfolio-level shared-capital accounting are not implemented.

## Recommendations / proposed refinements

- Require out-of-sample Johansen validity and monitor hedge-ratio sign/stability, but report reduced trading frequency rather than claiming improved win rate without trades.
- Choose contract tenors and roll dates ex ante; preserve old/new contract quotes for verifiable execution and block trades that would require unavailable prices.
- Impose volume-participation and gross-exposure caps; stress-test slippage and next-open gaps.
- Validate the same rules on additional independent pairs and longer data before drawing investment conclusions.
- Compare original and revised implementations on **identical** dates, contract selection, capital and transaction costs to isolate individual effects.

## Deliverable contents

- `scripts/run_ct_csc_zo_final.py`: one-command research audit runner
- `scripts/run_ct_csc_zo_native_engine.py`: optional original-engine diagnostic (not validated expiry-specific P&L)
- `research/ct_csc_zo_final/code/`: analysis code and tests
- `research/ct_csc_zo_final/inputs/`: CSC, CT and ZO dated-contract inputs
- `research/ct_csc_zo_final/config_snapshot.json`: reference parameters
- `research/ct_csc_zo_final/results/`: scenario-level equity, events, windows, summary and manifest
- `research/ct_csc_zo_final/legacy_audit_summary.json`: earlier audit context; **not** the current authoritative results

**Conclusion:** The dataset and research proxy are reproducible, and the results are highly sensitive to roll selection and statistical gates. The evidence does not yet establish a faithful, executable replication of Nour's reference strategy; it does support a substantive critique and specific validation priorities.
