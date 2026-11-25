# Offline daily paper signal validation

The causal replay matched all 1,188 paired strategy actions, including all six actionable signal dates and directions. The offline roll-v2 reconstruction matched all 18 reviewed transaction keys. The causal tickets matched 11 of those 18 keys. Full-history price rounding and execution-close roll information account for the remaining differences, detailed below. The strict replay exits 1 because those differences exceed the requested tolerances.

## Daily operation

Run once per configuration and UTC publication date. Use a dedicated CB/CSC position snapshot with the exact `as_of,local_symbol,qty,avg_cost` header. For a flat book, supply the header alone. The main snapshot is checked against the positions implied by prior tickets and their model close fills. A mismatch logs the expected and actual quantities by symbol and suppresses tickets. Exits, stops, time exits and rolls use the held contract quantity, which must agree with the supplied snapshot. Use separate output directories to avoid replacing the previous run. Append new dated bars with repeatable `--new-bars` arguments. The same contract/date can be repeated with identical input fields.

The daily signal uses source close D on run date D+1 UTC. It matches only equal source dates for the two legs and drops weekend source bars. The decision engine uses 199 paired warm-up observations, a first 200-bar fit and 50-bar refits, including the native deferral while holding and refit after exit. It uses the native stop, cooldown, exit, and filter order. Non-paired dates publish no new pair signal. Confirmed product rolls can be ticketed independently of paired observations. Open or close spread legs manually near the next paired close. Main and shadow use MKT instructions with a raw reference close, so the actual manual fill can differ from the close or the reference. Confirmed rolls use the next observed product close in the causal replay. The ticket uses the latest contract known on publication day. A volume cross at the execution close is only available on the following UTC publication date.

Main and shadow both target CB/CSC. The sizing formula is `h = abs(beta) * (CB raw close * 200) / (CSC raw close * 20000)`. Start with one CB lot. Use two if the relative hedge rounding error at one lot exceeds 25%. CSC lots are `round(n_CB * h)`. Values outside 1–8 reject both legs with `paper_size_out_of_range`. Configured account notional is $10 million per V1. The paper lot rule sets actual ticket size. The uncapped historical comparison uses the $10 million fixed configured notional and native 5% risk formula.

Shadow uses the same parameters with the Johansen gate disabled. Its `trade_in_paper` flag is false. Run it without `--positions` to use hypothetical model holdings and keep its output separate from submitted tickets. Its pre-registered window is 2026-11-30 through 2027-02-26 inclusive by run date. The primary metric is after-fee, after-slippage USD P&L for hypothetical shadow entries where main logged `johansen_reject`. The audit specifies next paired raw closes, $2 per contract per side and one tick of slippage per side, with open trades marked at window end. This program produces the shadow signals and tickets. Return scoring is downstream. The original history ends on 2026-04-10. The forward run uses the combined archive and top-up bars.

Shadow rejects `--positions`. The `shadow_entry_bar_date`, `shadow_entry_run_date`, `shadow_entry_fill_date` and `shadow_entry_z` fields distinguish the original signal, its publication, the modeled fill and entry z. Exclude trades with `shadow_evaluation_eligible=False` from the window scoring. The flag follows the original entry through holds, rolls and the exit signal. The main Johansen block remains a separate scoring criterion.

With the combined archive, the 2026-11-25 shadow run holds +1 CBF7 / -2 CSCF7. The decision close was 2026-10-22, entry z was -1.3303504289598564, and both publication and the modeled next paired close were on 2026-10-23. The position falls outside the shadow evaluation. The latest decision close was 2026-11-24 at z -2.5416476688182708. D1 uses that close to publish the two late-entry LMT tickets with action `initial_sync`.

Run all three books with `./scripts/paper/run_daily.ps1 -RunDate 2026-11-25` from PowerShell with separate traded-book snapshots. See the [IBKR Paper runbook](ibkr_runbook.md) for inputs, pending GTC orders and precedence.

`config_sha256` hashes the config bytes. `data_sha256` hashes the sorted, deduplicated market fields consumed through that UTC publication cutoff, across the products in the config. Tickets retain the fixed handoff schema. Join them to the signal row on `run_date,version,pair` for both hashes. Ticket IDs are deterministic for a run date, version, pair, leg and dated symbol. Retain already submitted IDs when repeating a run.

## Replay results

The uncapped replay uses the frozen two-pair V1 config. The capped replay uses the approved CB/CSC paper config. CSC/ZO remains supported by configuration and is exercised in the uncapped replay.

| Pair | Paired dates | Matching actions | Causal z within 1e-9 relative | Max relative z error | Causal beta within 1e-9 relative | Max relative beta error | Offline roll-v2 transaction keys | Causal ticket fill keys |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CBCSC | 592/592 | 592/592 | 0/592 | 0.000367656681859 | 0/592 | 4.18972327018e-06 | 8/8 | 4/8 |
| CSCZO | 596/596 | 596/596 | 0/596 | 0.00350653662874 | 0/596 | 6.20965003077e-05 | 10/10 | 7/10 |

Native V1 aggregated fills matched all 12 leg submissions by execution source date, product, side and quantity. CBCSC signalled long on 2024-12-18 and time-exited on 2025-01-27. CSCZO signalled short on 2024-05-21, stopped on 2024-06-11, signalled long on 2025-07-11, and exited on 2025-08-05. All six signals published on D+1 UTC and model spread fills used the next paired source close.

**Root cause of every z and beta variance.** The T1 selector builds a close series with the same ratio adjustments represented on a fixed forward scale. The reviewed control rounds to six decimals on the fully backward-adjusted scale, which uses future roll factors. Rebasing the causal series by its terminal factor and rounding reproduced every archived close across the complete and identical product calendars (CB 809/809, CSC 825/825, ZO 821/821). Rerunning the native mixins on those archived control levels yielded **1,188/1,188 z and 1,188/1,188 beta** within 1e-9 relative. The daily program keeps the causal representation to avoid leaking that terminal scale. The generated `decision_variances.csv` files list each difference.

**Every causal event-key difference.** Each roll row below covers both old close and new open, with the same side and amount as the raw position. The reference assumes switches can execute at the close that reveals the crossover. The ticket can first be issued after publication.

| Pair | Cause | Reviewed close and contract(s) | Causal paper model close and contract(s) |
| --- | --- | --- | --- |
| CBCSC | CB volume roll | 2025-01-06 CBG5 → CBH5 | 2025-01-07 CBG5 → CBH5 |
| CBCSC | CSC Friday volume roll | 2025-01-24 CSCG5 → CSCH5 | 2025-01-27 CSCG5 → CSCH5 |
| CSCZO | CSC volume roll | 2024-06-03 CSCN4 → CSCQ4 | 2024-06-04 CSCN4 → CSCQ4 |
| CSCZO | ZO switches at the entry execution close | 2025-07-14 SELL ZOZ5 | 2025-07-14 SELL ZOU5, then 2025-07-15 BUY ZOU5 and SELL ZOZ5 |

The comparison writes `transactions_compare.csv` with native quantities, raw quantities at offline roll-v2 close keys and causal paper quantities. The table below covers every offline transaction row by its entry sizing basis. Subsequent rolls and exits inherit the corresponding entry quantities. The extra causal ZO roll carries the 234 lots from the July entry.

| Pair and signal | Transaction rows and source dates | Native qty A/B | Raw qty at native NAV | Raw qty at fixed $10m |
| --- | --- | ---: | ---: | ---: |
| CBCSC 2024-12-18 | Entry both legs 12-19, CB roll close/open 01-06, CSC roll close/open 01-24, exit both legs 01-28 | 66/81 | 96/90 | 96/90 |
| CSCZO 2024-05-21 | Entry both legs 05-22, CSC roll close/open 06-03, exit both legs 06-12 | 112/218 | 127/202 | 127/202 |
| CSCZO 2025-07-11 | Entry both legs 07-14, exit both legs 08-06 | 6/224 | 6/220 | 6/234 |

The first two groups differ solely on the raw versus synthetic signal-price bases at integer-lot precision. For the last group, raw signal prices at the native NAV of $9,379,610.34 reduce ZO from 224 to 220. Changing to the fixed $10 million notional increases it to 234. Entry prices, NAV and both counterfactual quantities are in `entry_sizing_compare.csv`. This comparison uses the reviewed synthetic NAV for attribution, with no performance claim for that sizing basis or paper execution.

### Capped main tickets

All eight legs are MKT, USD and one contract per leg. CB routes to CME at $200 per native price unit and CSC to CME at $20,000. Quantity stays fixed through the rolls.

| Run date UTC | Signal or roll source date | Reason | Tickets with raw reference closes |
| --- | --- | --- | --- |
| 2024-12-19 | 2024-12-18 | entry | BUY CBG5 @ 261.5, SELL CSCG5 @ 1.805 |
| 2025-01-07 | 2025-01-06 | roll | SELL CBG5 @ 266.1, BUY CBH5 @ 270.525 |
| 2025-01-25 | 2025-01-24 | roll | BUY CSCG5 @ 1.81, SELL CSCH5 @ 1.793 |
| 2025-01-28 | 2025-01-27 | time_exit | SELL CBH5 @ 261.25, BUY CSCH5 @ 1.844 |

The last available CB/CSC decision (2026-04-10 bar, 2026-04-11 run) has z −0.11876160553477354, distance to entry 1.8812383944652264, and `no_crossover`. The replay uses the supplied eligible-contract universe and therefore inherits its selection limitations. These are historical and simulated checks. No live fills, broker connectivity, or out-of-sample returns were tested. Native estimation emitted the same statsmodels complex-cast warnings as the reviewed run.

## Reproduce

Run in PowerShell from the repository root.

```powershell
$bars = 'C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/eligible_dated_contract_bars.csv.gz'
$prices = 'C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105'
$control = 'C:/Users/25408/orca/workspaces/commodities_statistical_arb/roll-v2-backtest/data/future/backtest/roll_v2_20261112/comparison/corrected_v3/v1_control'
$v1 = 'C:/Users/25408/orca/workspaces/commodities_statistical_arb/waspfish/data/future/backtest/pdf14_cb_csc_zo_20261105/V1'
C:/Users/25408/miniconda3/envs/statarb/python.exe scripts/paper/replay_check.py --dated-bars $bars --config src/config/paper/main.json --control-prices-dir $prices --control-dir $control --v1-dir $v1 --out-dir data/paper/replay_final
C:/Users/25408/miniconda3/envs/statarb/python.exe -m pytest -q tests/paper/test_daily_signal.py
'as_of,local_symbol,qty,avg_cost' | Set-Content -Encoding ascii data/paper/flat_positions.csv
C:/Users/25408/miniconda3/envs/statarb/python.exe scripts/paper/daily_signal.py --dated-bars $bars --config src/config/paper/main.json --positions data/paper/flat_positions.csv --pair CBCSC --as-of 2024-12-19 --out-dir data/paper/cli_main
C:/Users/25408/miniconda3/envs/statarb/python.exe scripts/paper/daily_signal.py --dated-bars $bars --config src/config/paper/shadow.json --pair CBCSC --as-of 2024-12-19 --out-dir data/paper/cli_shadow
```
