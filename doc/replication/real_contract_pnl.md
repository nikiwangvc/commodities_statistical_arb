# Real-contract P&L ledger: CB/CSC and CSC/ZO

Post-hoc T4 audit. Returns and win rates are fractions; numbers below are unrounded Python outputs. Each pair starts with $10,000,000.

Signals, frozen beta/sigma, directions and execution times are V1. A fill timestamp D+1 uses the raw source-date D close (publication lag preserved), not the following day’s close. Same qty aggregates V1 partial fills. Resized calls the unchanged repo `dollar_neutral_qty` with 5% risk, stop distance 4−2, raw signal-date front prices, current ledger NAV and Python integer rounding. Positions retain those quantities through rolls.

At a front roll, the old dated contract is marked and closed and the new dated contract opened at their respective raw closes, charging $2 per contract per side. A final exit closes the contract owned before that close without reopening it. Daily metrics retain V1’s paired observation calendar; intervening roll dates are processed and included in peak leverage. Futures equity changes by variation P&L less fees; there is no cash purchase of notional. Sharpe uses rf 0, sqrt(252), ddof 1; CAGR uses 252 / number of daily returns. Trades count spread round trips, not roll segments.

## CBCSC

| ledger | total return | CAGR | max DD | Sharpe | trades | win rate | fees USD | max gross leverage |
|---|---|---|---|---|---|---|---|---|
| V1 (adjusted; summary.json) | -0.032922701999999915 | -0.014172997129347498 | -0.040924072020265934 | -0.5420791210384928 | 1 | 0.0 | 588.0 | 0.8831201117965306 |
| same_qty | -0.026004600000000044 | -0.011172101217427732 | -0.031594815766506246 | -0.5135815574746501 | 1 | 0.0 | 1176.0 | 0.6878919282036577 |
| resized | -0.033184800000000014 | -0.014286930264737041 | -0.04113456157687845 | -0.5440962070950152 | 1 | 0.0 | 1488.0 | 0.8902657952852479 |

### same_qty

| trade | net P&L USD |
|---|---|
| 1 | -260046.0 |

Contract segments (signed quantity; each row includes entry and exit fees):

| trade | contract | qty | entry source date | exit source date | entry raw | exit raw | gross P&L USD | fees USD | net P&L USD | exit |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | CBG5 | 66.0 | 2024-12-19 | 2025-01-06 | 263.5 | 266.1 | 34320.0000000003 | 264.0 | 34056.0000000003 | roll_close |
| 1 | CSCG5 | -81.0 | 2024-12-19 | 2025-01-24 | 1.82 | 1.81 | 16200.000000000015 | 324.0 | 15876.000000000015 | roll_close |
| 1 | CBH5 | 66.0 | 2025-01-06 | 2025-01-28 | 270.525 | 258.5 | -158729.9999999997 | 264.0 | -158993.9999999997 | exit |
| 1 | CSCH5 | -81.0 | 2025-01-24 | 2025-01-28 | 1.793 | 1.886 | -150659.99999999994 | 324.0 | -150983.99999999994 | exit |

### resized

| trade | net P&L USD |
|---|---|
| 1 | -331848.0 |

Contract segments (signed quantity; each row includes entry and exit fees):

| trade | contract | qty | entry source date | exit source date | entry raw | exit raw | gross P&L USD | fees USD | net P&L USD | exit |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | CBG5 | 96.0 | 2024-12-19 | 2025-01-06 | 263.5 | 266.1 | 49920.00000000044 | 384.0 | 49536.00000000044 | roll_close |
| 1 | CSCG5 | -90.0 | 2024-12-19 | 2025-01-24 | 1.82 | 1.81 | 18000.000000000015 | 360.0 | 17640.000000000015 | roll_close |
| 1 | CBH5 | 96.0 | 2025-01-06 | 2025-01-28 | 270.525 | 258.5 | -230879.99999999956 | 384.0 | -231263.99999999956 | exit |
| 1 | CSCH5 | -90.0 | 2025-01-24 | 2025-01-28 | 1.793 | 1.886 | -167399.99999999994 | 360.0 | -167759.99999999994 | exit |

## CSCZO

| ledger | total return | CAGR | max DD | Sharpe | trades | win rate | fees USD | max gross leverage |
|---|---|---|---|---|---|---|---|---|
| V1 (adjusted; summary.json) | -0.038445273999999974 | -0.01646687561600879 | -0.08387092494046633 | -0.5055681515405854 | 2 | 0.5 | 2240.0 | 0.9146806099095521 |
| same_qty | -0.03840980000000005 | -0.016451508084827093 | -0.0852055192048643 | -0.5216637356253596 | 2 | 0.5 | 2688.0 | 0.8838426622394712 |
| resized | -0.038883800000000135 | -0.016656874480725947 | -0.08393671372958511 | -0.5103408638702427 | 2 | 0.5 | 2728.0 | 0.9202482358624184 |

### same_qty

| trade | net P&L USD |
|---|---|
| 1 | -621378.0 |
| 2 | 237280.0 |

Contract segments (signed quantity; each row includes entry and exit fees):

| trade | contract | qty | entry source date | exit source date | entry raw | exit raw | gross P&L USD | fees USD | net P&L USD | exit |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | CSCN4 | -112.0 | 2024-05-22 | 2024-06-03 | 1.972 | 2.043 | -159040.00000000038 | 448.0 | -159488.00000000038 | roll_close |
| 1 | CSCQ4 | -112.0 | 2024-06-03 | 2024-06-12 | 2.055 | 2.083 | -62720.00000000006 | 448.0 | -63168.00000000006 | exit |
| 1 | ZON4 | 218.0 | 2024-05-22 | 2024-06-12 | 366.75 | 330.25 | -397850.0 | 872.0 | -398722.0 | exit |
| 2 | CSCU5 | 6.0 | 2025-07-14 | 2025-08-06 | 1.862 | 1.887 | 2999.9999999999895 | 24.0 | 2975.9999999999895 | exit |
| 2 | ZOZ5 | -224.0 | 2025-07-14 | 2025-08-06 | 362.5 | 341.5 | 235200.0 | 896.0 | 234304.0 | exit |

### resized

| trade | net P&L USD |
|---|---|
| 1 | -621934.0000000019 |
| 2 | 233096.0 |

Contract segments (signed quantity; each row includes entry and exit fees):

| trade | contract | qty | entry source date | exit source date | entry raw | exit raw | gross P&L USD | fees USD | net P&L USD | exit |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | CSCN4 | -127.0 | 2024-05-22 | 2024-06-03 | 1.972 | 2.043 | -180340.00000000044 | 508.0 | -180848.00000000044 | roll_close |
| 1 | CSCQ4 | -127.0 | 2024-06-03 | 2024-06-12 | 2.055 | 2.083 | -71120.00000000006 | 508.0 | -71628.00000000006 | exit |
| 1 | ZON4 | 202.0 | 2024-05-22 | 2024-06-12 | 366.75 | 330.25 | -368650.0 | 808.0 | -369458.0 | exit |
| 2 | CSCU5 | 6.0 | 2025-07-14 | 2025-08-06 | 1.862 | 1.887 | 2999.9999999999895 | 24.0 | 2975.9999999999895 | exit |
| 2 | ZOZ5 | -220.0 | 2025-07-14 | 2025-08-06 | 362.5 | 341.5 | 231000.0 | 880.0 | 230120.0 | exit |

## Interpretation and caveats

- Ratio-adjusted prices are useful for signals but change the dollar price level and contract P&L. Same qty isolates re-marking while leaving all V1 orders fixed.
- Resizing changes integer quantities because raw signal-date notionals differ; subsequent trades also use the revised ledger NAV. Beta and sigma remain V1 estimates from adjusted series, so this is not a refit or a new signal backtest.
- Explicit roll close/open fees are additional to V1 entry/exit commissions. Roll price gaps themselves are not booked as profit: each contract earns only its own close-to-close changes.
- Missing-price requests: 0; every request is logged in `stale_prices.csv` with observation date and stale flag. Historical lookup uses only the same dated contract’s last observed close at or before the requested date; it never fills from a future close. Segment CSVs also flag stale entry/exit prices. Unchanged V1 schedules and the input front-roll selection are inherited assumptions, not proof of live executability.
- No slippage, financing, monthly drawdown gate or capacity restriction is added. Only one and two spread trades are observed; these results do not establish an investment edge.

## Reproduce

Merged `pu/cb-csc-zo-replication` before running. Config: `src/config/replication/pdf14_cb_csc_zo_v1.json`; src files were read only. V1 manifest is retained in the input directory.

```powershell
& "C:/Users/25408/miniconda3/envs/statarb/python.exe" scripts/real_contract_ledger.py --v1-dir "C:/Users/25408/orca/workspaces/commodities_statistical_arb/waspfish/data/future/backtest/pdf14_cb_csc_zo_20261105/V1" --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105" --dated-bars "C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/eligible_dated_contract_bars.csv.gz" --out-dir "C:/Users/25408/orca/workspaces/commodities_statistical_arb/shad/data/future/backtest/pdf14_cb_csc_zo_20261105/real_contract" --doc "C:/Users/25408/orca/workspaces/commodities_statistical_arb/shad/doc/replication/real_contract_pnl.md"
```

Outputs: `data/future/backtest/pdf14_cb_csc_zo_20261105/real_contract/` (gitignored): per pair/mode daily equity, events, contract segments, trades, sizing and summary; top-level stale-price log and input provenance.
