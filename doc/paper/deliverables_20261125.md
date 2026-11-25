# CB/CSC IBKR Paper Deliverables Summary — 2026-11-25

Offline readiness package for Pu's manual **CB/CSC** IBKR Paper forward test (paired close signal D → D+1 UTC ticket → manual IBKR Paper execution near next paired close; **shadow** `johansen_filter=false` logged offline only for `2026-11-30..2027-02-26`). **All checks below are verified offline only; no broker connection or live IBKR fills exist yet.**

## 1. Runnable Files and Exact Reproduction Commands

Run all commands in PowerShell from the root of any checkout of branch `pu/paper-day1` or later (for example, `C:\Users\25408\orca\commodities_statistical_arb` once merged, or a worktree checkout), using `C:\Users\25408\miniconda3\envs\statarb\python.exe` directly (`conda` is not on `PATH`).

- **T-A Audit** (`scripts/paper/audit_counts.py` — `doc/paper/audit_and_candidate.md`):

```powershell
C:\Users\25408\miniconda3\envs\statarb\python.exe scripts/paper/audit_counts.py --audit-dir C:/Users/25408/orca/workspaces/commodities_statistical_arb/roll-v2-backtest/data/future/backtest/roll_v2_20261112/comparison/corrected_v3 --prices-dir "C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105"
```

- **T-B Daily Signal & Replay** (`scripts/paper/daily_signal.py`, `scripts/paper/replay_check.py`, `tests/paper/test_daily_signal.py`, `src/config/paper/{main,shadow}.json` — `doc/paper/daily_signal_validation.md`):

```powershell
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
$bars = 'C:/CU/IEOR 4511/pdf14_collection_work/data/dated_contracts/eligible_dated_contract_bars.csv.gz'
$prices = 'C:/CU/IEOR 4511/pdf14_collection_work/continuous_20261105'
$control = 'C:/Users/25408/orca/workspaces/commodities_statistical_arb/roll-v2-backtest/data/future/backtest/roll_v2_20261112/comparison/corrected_v3/v1_control'
$v1 = 'C:/Users/25408/orca/workspaces/commodities_statistical_arb/waspfish/data/future/backtest/pdf14_cb_csc_zo_20261105/V1'
& $py scripts/paper/replay_check.py --dated-bars $bars --config src/config/paper/main.json --control-prices-dir $prices --control-dir $control --v1-dir $v1 --out-dir data/paper/replay_final
& $py -m pytest -q tests/paper/test_daily_signal.py
'as_of,local_symbol,qty,avg_cost' | Set-Content -Encoding ascii data/paper/flat_positions.csv
& $py scripts/paper/daily_signal.py --dated-bars $bars --config src/config/paper/main.json --positions data/paper/flat_positions.csv --pair CBCSC --as-of 2024-12-19 --out-dir data/paper/cli_main
& $py scripts/paper/daily_signal.py --dated-bars $bars --config src/config/paper/shadow.json --pair CBCSC --as-of 2024-12-19 --out-dir data/paper/cli_shadow
```

- **T-C IBKR Mapping & Reconciliation** (`scripts/paper/ibkr_mapping.py`, `scripts/paper/reconcile_ibkr.py`, `tests/paper/test_reconcile.py` — `doc/paper/reconciliation_validation.md`; full fixture CLI pipeline also in `doc/paper/reconciliation_validation.md`):

```powershell
$py = 'C:/Users/25408/miniconda3/envs/statarb/python.exe'
& $py -m unittest discover -s tests/paper -p test_reconcile.py -v
```

- **T-E Databento Top-Up** (`scripts/paper/databento_topup.py`, `scripts/paper/ingest_topup.py`, `tests/paper/test_ingest_topup.py` — `doc/paper/databento_topup.md`):

```powershell
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
& $py -B tests/paper/test_ingest_topup.py
# Paid top-up & ingest (Pu runs tonight with Databento API key):
& $py -B scripts/paper/databento_topup.py --quote
& $py -B scripts/paper/databento_topup.py --execute --budget 2
& $py -B scripts/paper/ingest_topup.py
```

- **Merged test suite** (`tests/paper/*`):

```powershell
C:\Users\25408\miniconda3\envs\statarb\python.exe -m pytest -v tests/paper
```

## 2. Validations Passed Today (Verified Offline Only)

- **T-B (`doc/paper/daily_signal_validation.md`) — verified offline only**:
  - **1,188/1,188** paired strategy actions matched (CBCSC **592/592**, CSCZO **596/596**), including all 6 actionable signal dates and directions.
  - **1,188/1,188** z and beta matched within 1e-9 relative when rerun on archived control levels (vs 0/1,188 directly on causal forward levels due to 6-decimal rounding on the backward-adjusted full-history scale in control; rebased closes match control CB `809/809`, CSC `825/825`, ZO `821/821`).
  - **11/18** causal ticket keys matched the 18/18 offline roll-v2 close keys (CBCSC 4/8, CSCZO 7/10); the 7 differences stem from 4 documented execution-close roll dates (`2025-01-06`→`01-07` CB, `2025-01-24`→`01-27` CSC, `2024-06-03`→`06-04` CSC, `2025-07-14`→`07-15` ZO) where volume cross is only published at D+1 UTC, plus backward-scale rounding and raw/fixed-notional sizing. **Strict replay exits 1 by design**; **8/8** unit tests pass.
- **T-C (`doc/paper/reconciliation_validation.md`) — verified offline only (synthetic IBKR exports)**:
  - **6/6** fixture cases pass (exact match + TWS equivalence + `compare_replication_outputs.py` `6 files: ALL_EQUIVALENT`; partial fill; rejected orders; one-leg fill; `$330` price slippage; manual `TEST-` round trip `-$9` broker equity with `$0` strategy equity impact).
  - **$9,739,954** three-way equity match (strategy, replay, broker equity within `$0.01`, `broker_residual = 0`) over `2024-12-19..2025-01-28`.
- **T-E (`doc/paper/databento_topup.md`) — verified offline only (mocked quote; 20-day real archive holdout)**:
  - **Holdout byte-identical**: restored **359 rows** (CB 133, CSC 173, ZO 53) to the **86,060-row** archive with `eligible_dated_contract_bars.csv.gz` unchanged and all 6 continuous series (`CB`, `CB2`, `CSC`, `CSC2`, `ZO`, `ZO2`) byte-identical to baseline (**2/2** tests pass).
- **Merged test suite (`tests/paper/`) — verified offline only on merged branch**: **16 passed** (`8` T-B + `2` T-E + `6` T-C).

## 3. What Pu Must Do Tonight (IBKR Paper + Databento)

1. **Databento top-up (`doc/paper/databento_topup.md`)**: run `--quote` (enter key at hidden prompt; confirm 6 `quoted_nonempty` requests and total ≤ `$2.00`), run `--execute --budget 2`, run `ingest_topup.py`, and inspect `continuous_latest/manifest.json` + `build_report.json`.
2. **IBKR Paper setup (`doc/paper/ibkr_runbook.md` §1–§3)**: confirm `Paper Trading` title bar + `DU` account prefix + separate paper username, CME futures permissions, CB/CSC market-data type (real-time vs delayed), CB (`200`, cents/lb) and CSC (`20000`, USD/lb) contract specs, and execute a 1-lot `TEST-` round trip (open then close) to verify execution report, USD commission, and flat position return.
3. **Day-1 signal, export, and reconciliation (`doc/paper/ibkr_runbook.md` §4–§6)**: run `daily_signal.py` for `main` and `shadow` on updated bars, export single-day Flex (`Trades`, `Open Positions`, `Change in NAV`), `Orders`, and `TWS Trade Log`, and run `ibkr_mapping.py` + `reconcile_ibkr.py`.

## 4. What Pu Can Honestly Report Tomorrow

- **Done (offline)**: CB/CSC chosen over CSC/ZO (shared `CME` session, stable traded `β` 0.6468, economic dairy link); pre-registered paper sizing (`1–2` CB, `1–8` CSC) and Johansen-off `shadow` protocol (`2026-11-30..2027-02-26`); full daily signal, Databento top-up/ingest, and 3-book IBKR reconciliation pipelines passing **16/16** offline tests; operator runbook ready.
- **Not done yet**: Live Databento top-up (`2026-04-10`..`2026-11-24`), IBKR Paper login/permission/data checks, `TEST-` connectivity trade, **no IBKR fills exist yet**, and the **protected-path automation changes (`doc/paper/audit_and_candidate.md` §3) are not implemented and await Pu's approval**.
- **Key risks**: Natural `main` entry in two weeks is **unlikely** (**~1.6%** at 0.42 entries/yr; `shadow` **~21%** at 6.3 crossings/yr; reviewed backtests lose money so this trial tests plumbing, not edge); thin CB volume (`21.8%` of days `< 20` lots) and monthly rolls (`~12.1/yr`); CB cents/lb vs CSC USD/lb quote-unit / `200` vs `20000` multiplier hazard; unapproved live automation unsafe to run as-is; multi-day Flex drops `OrderReference`.
