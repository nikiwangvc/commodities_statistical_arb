# RSZW Report Replication: Entry-Only Revision

Repository branch: `data`. Actual instruments: RS/ZW. Repository folder: `research/RSZW Report Replication/`.

**Scope: change entry only. Current absolute z must remain strictly above 2 while moving toward zero. The original absolute spread-level z > 4 stop remains unchanged. No spread-return-sigma stop was introduced.**

## Results and preserved baseline

Same evaluation dates (2023-11-20 to 2026-04-10), 585 evaluation observations, input snapshots, USD 10m initial capital, native CAD/USD accounting, parameters and cost scenarios.

| Metric | Previous baseline | Entry revision | Previous +30bp | Entry revision +30bp |
|---|---:|---:|---:|---:|
| Total return | 5.10% | 9.12% | 2.28% | 7.11% |
| Calendar CAGR | 2.11% | 3.72% | 0.95% | 2.92% |
| Max drawdown | -6.09% | -3.74% | -6.86% | -3.75% |
| Sharpe | 0.326 | 0.931 | 0.166 | 0.724 |
| Completed trades | 3 | 3 | 3 | 3 |
| Winning trades | 3 | 2 | 2 | 2 |
| Win rate | 100.00% | 66.67% | 66.67% | 66.67% |
| Final equity USD | 10,510,475.77 | 10,912,366.83 | 10,227,693.53 | 10,710,815.30 |

The revised sample has three trades and no terminal positions. Better historical return in this comparison is not independent evidence of an edge: both versions use the same sample and only three trades. No parameter optimization was performed.

## Operational entry definition

For a fixed current model, compute z for today and the preceding observation. Require:

1. abs(current_z) > 2.
2. abs(current_z) < abs(previous_z).
3. previous_z and current_z have the same sign.
4. All inherited cointegration, half-life, cooldown and position-state gates pass.

Positive z enters short spread; negative z enters long spread. Previous z is recomputed using the current beta, mean and sigma so a refit discontinuity cannot masquerade as reversion. One-observation improvement is an explicit interpretation of the report's unspecified "signs of mean reversion."

Examples: 3.0 → 2.7 permits a short entry; -3.0 → -2.7 permits a long entry; 2.2 → 1.9 does not enter. The retained original entry guard still blocks abs(z) > 4.

## Unchanged rules

- Stop: inherited absolute spread-level z > 4. This is not a four-sigma spread-return stop.
- Position sizing: inherited `(4−2) × spread-level sigma` distance, nominal 5% risk and existing notional ceiling; CAD/USD conversion unchanged.
- Mean-reversion exit at 0.5, 40-calendar-day holding limit, half-life filter and stop cooldown unchanged.
- Gold-method 200/50 training and deferred updates, including the current completed observation, unchanged.
- Data construction, dates, fees, additional 30bp cash-cost assumption, synchronized native matching and terminal handling unchanged.

Position-dependent estimation update dates can change as a consequence of different entry and holding dates; the estimation algorithm itself was not changed.

## Actual entry decisions

| Source signal date | Previous z under same fit | Current z | Direction |
|---|---:|---:|---|
| 2024-07-17 | 2.5921 | 2.2709 | Short spread |
| 2024-08-27 | 3.3398 | 3.0244 | Short spread |
| 2026-03-30 | -2.2477 | -2.1494 | Long spread |

## Trade outcomes

Dates below are source-bar labels; bars become available D+1 UTC. Native orders fill only after the next synchronized pair is available.

| Entry | Exit | Calendar days | Net USD at exit, commission only | Net USD at exit, +30bp |
|---|---|---:|---:|---:|
| 2024-07-18 | 2024-08-27 | 40 | -82,553.30 | -119,522.06 |
| 2024-08-28 | 2024-09-16 | 19 | 409,538.29 | 370,798.98 |
| 2026-03-31 | 2026-04-10 | 10 | 589,870.62 | 463,633.41 |

Realized CAD remains in CAD and is translated after exit, so trade USD P&L at exit does not sum exactly to final account profit.

## Validation

- Five entry-rule tests pass, including rejection of the old inside-2 crossover.
- Automated source comparison confirms only entry block 6 differs from the inherited signal routine; original stop and estimation methods are inherited unchanged.
- Saved effective parameters and all three input snapshots match the preserved baseline.
- All entry signals satisfy the new outside-2, same-side reversion conditions.
- Original stop implementation is unchanged; there were zero stop signals in the completed revised runs, so this sample does not empirically test a stop event.
- Independent native-account and currency-specific position-P&L reconciliation, input hashes, model fits and chronological fill checks pass.
- Maximum order participation is approximately 4.78% of recorded daily volume; no zero-volume-day orders. This is not proof of achievable execution.

An initial engineering run failed due to a sizing-wrapper recursion before usable results were produced. It was retained outside the final package under `data/future/backtest/rs_zw_entry_only_failed_wrapper_20261106`. The corrected final run is the sole completed entry-revision experiment here.

## Reproduction

```sh
.venv-rszw/bin/python "research/RSZW Report Replication/run.py" backtest --output data/future/backtest/rs_zw_entry_new_run
.venv-rszw/bin/python "research/RSZW Report Replication/run.py" validate-entry data/future/backtest/rs_zw_entry_new_run
```

Use a new output directory. The old baseline remains in `results/`; the new outputs are in `results_entry_only/`. The latter retains inherited scenario directory names (`gold_cost_baseline` means commission only, not the old entry rule); `entry_config.json` and the saved run configuration identify the entry revision.

- [Entry configuration](entry_config.json)
- [New comparison](results_entry_only/comparison.csv)
- [Entry-only validation](results_entry_only/entry_only_verification.json)
- [Previous baseline and reference-report comparison](REPORT.md)

The earlier limitations remain: synthetic continuous-price P&L, unverified dated-contract roll execution, assumed FX availability, no financing or monthly portfolio gate, and insufficient trade count. This is closer to the report's entry wording, not a full exact reproduction of all report rules.
