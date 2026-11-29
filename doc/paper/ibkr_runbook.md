# IBKR Paper Runbook — CB/CSC Forward Test

Manual IBKR Paper procedure for Pu (`CB` / `CSC`). **Never** run automated live modules (`src/cli/live_multi.py`, `src/runners/**`, `src/brokers/ib/**`, `docker compose up`) — those protected paths remain unapproved and have known contract/sizing/fill-accounting bugs (`doc/paper/audit_and_candidate.md` §2–§3).

Run all commands in PowerShell from the root of any checkout of branch `pu/paper-day1` or later (for example, `C:\Users\25408\orca\commodities_statistical_arb` once merged, or a worktree checkout); `conda` is not on `PATH`, so invoke the `statarb` interpreter explicitly:

```powershell
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
```

---

## 1. Confirm Paper Mode, Permissions, and Market Data

1. Log into IBKR using your **Paper Trading** username (confirm the paper username differs from your live username).
2. Verify in TWS/Client Portal:
   - The TWS title bar / banner explicitly says **Paper Trading** (Simulated Trading).
   - The account ID starts with **`DU`** (`DU...`, paper prefix) in the Account Window / Client Portal header. Do **not** record the full ID in repo files or chat.
   - **CME Futures trading permissions** are enabled (`verify in TWS/Client Portal` under Account Settings / Trading Permissions for Futures → United States / CME).
   - **CME Dairy market data** status for **`CB`** (Cash-Settled Butter) and **`CSC`** (Cash-Settled Cheese): `verify in TWS/Client Portal` on watchlist quote rows whether quotes are **real-time** or **delayed** (delayed indicator/badge).
3. Record Day 1 evidence under gitignored `data/paper/runs/<YYYY-MM-DD>/evidence/`:
   - **Screenshots** (mask or crop out any full account ID): (a) TWS title bar showing `Paper Trading` + `DU` prefix only, (b) CME futures trading permission status, (c) `CB` and `CSC` market-data rows showing real-time vs delayed status.
   - **Short text note** (`paper_mode_check.txt`): UTC timestamp, paper username != live username confirmed, `DU`-prefixed paper mode confirmed (no full ID), CME futures permission status, and whether `CB`/`CSC` market data is real-time or delayed.

---

## 2. Contract Check (`CB` and `CSC` Dated Contracts)

Before placing any `TEST-` or strategy order, inspect the target dated contracts named by `order_ticket.csv` (or `signal_log.csv` `contract_a` / `contract_b`) in TWS Contract Description (`verify in TWS/Client Portal`):

| Field | `CB` (Leg A) | `CSC` (Leg B) | Source / Check |
|---|---|---|---|
| **Local Symbol** | Dated `CB<Month><Year>` matching ticket | Dated `CSC<Month><Year>` matching ticket | Must match `order_ticket.csv` `local_symbol` (or map via `contract_map.csv`) |
| **Expiry** | Matches dated contract month/year | Matches dated contract month/year | Confirm Last Trading Day in TWS Contract Description |
| **Exchange** | `CME` (`XCME` in Databento) | `CME` (`XCME` in Databento) | Both legs on `CME` (`scripts/paper/daily_signal.py:44`) |
| **Currency** | `USD` | `USD` | Common ledger currency |
| **Multiplier** | **`200`** USD per price unit | **`20000`** USD per price unit | `src/config/paper/main.json`; 20,000 lbs per contract |
| **Quote Units** | **cents/lb** (e.g., `183.75`–`265.5`) | **USD/lb** (e.g., `1.697`–`1.82`) | 1 tick: CB `0.025` = `$5`; CSC `0.001` = `$20` (`doc/paper/audit_and_candidate.md` §2) |

- **Critical quote-unit guard**: confirm TWS quotes `CB` in **cents/lb** (~`180`–`270`) and `CSC` in **USD/lb** (~`1.50`–`2.20`). Marks, tickets, and broker prices must use the same quoted unit (`doc/paper/ibkr_field_mapping.md`). If TWS displays `CB` in USD/lb or a different multiplier, stop and align units/multipliers before trading or reconciling.
- If TWS/Flex omits `Local Symbol`, record `conid,symbol,expiry,local_symbol,multiplier` in `contract_map.csv` for `--contract-map` (`doc/paper/ibkr_field_mapping.md`).

---

## 3. Manual Connectivity Test (`TEST-` Order, Separate from Strategy)

Purpose: verify Paper order entry, fill reporting, commissions, and T-C `manual` ledger isolation (`doc/paper/reconciliation_validation.md`, `doc/paper/audit_and_candidate.md` §5). **This proves connectivity and reconciliation only; it is NOT a strategy fill.**

1. Pick one dated `CB` or `CSC` contract verified in §2, outside any active strategy position (or isolated strictly by `Order Ref`).
2. `verify in TWS/Client Portal` that the **Order Ref** column/field is visible in Order Entry before submitting.
3. Place **1 lot** to **open**, then **1 lot** opposite side to **close** (round trip back to flat), setting **Order Ref** on **both** orders to start with **`TEST-`** (for example `TEST-CONN-OPEN` and `TEST-CONN-CLOSE`).
   - Never use `TEST-` on any strategy ticket (`reconcile_ibkr.py` rejects `ticket_id` starting with `TEST-`).
4. Verify in TWS Trade Log / Account Window / Activity Flex:
   - **Execution report**: `ExecID`, `OrderID`, `OrderReference` (`TEST-...`), dated `Local Symbol`, `Expiry`, `Side`, `Qty = 1`, `Price`, timestamp.
   - **Commission**: USD commission populated (`IBCommission` / `Commission`).
   - **Position change**: `1` lot after open, returning to `0` (flat) after close.
5. `ibkr_mapping.py` automatically marks `order_ref` starting with `TEST-` as `is_manual_test=true`, and `reconcile_ibkr.py` isolates those fills and fees in `manual_pnl` with **zero change** to `strategy_equity` or strategy positions.

---

## 4. Daily Strategy Run

### (a) Data: Databento Top-Up (Tonight) and Daily Incremental Bars

Run tonight (`2026-11-25`) from the repository root (`doc/paper/databento_topup.md`):

```powershell
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
& $py -B scripts/paper/databento_topup.py --quote
```

1. Enter your Databento API key at the hidden prompt (`getpass`; held in memory only).
2. Review the printed summary and `C:\CU\IEOR 4511\pdf14_collection_work\inventory\databento_topup_20261125_quote.json`:
   - Confirm 6 requests (`definition` and `ohlcv-1d` for `CB`, `CSC`, `ZO`), each `quoted_nonempty` with positive `record_count`.
   - Confirm `quoted_total_usd` is at most **`$2.00`** and UTC bounds cover `2026-04-10T00:00:00Z` to `2026-11-25T00:00:00Z`.
3. Only after confirming the quote, download and ingest (`doc/paper/databento_topup.md`):

```powershell
& $py -B scripts/paper/databento_topup.py --execute --budget 2
# Run only after download exits successfully.
& $py -B scripts/paper/ingest_topup.py
```

4. Inspect outputs under `C:\CU\IEOR 4511\pdf14_collection_work`:
   - `continuous_latest\manifest.json`: verify April 10 overlap rows (archive expects `CB` `13`, `CSC` `12`, `ZO` `3`), `appended_rows`, `rejections`, `last_eligible_date`, and hashes (`doc/paper/databento_topup.md`).
   - `continuous_latest\build_report.json`: review series end dates, held-contract gaps, multiplier warnings, and roll checks.
   - Combined bars output: `C:\CU\IEOR 4511\pdf14_collection_work\data\dated_contracts\eligible_dated_contract_bars_through_latest.csv.gz`.
   - Check actual charges in your Databento account. On any future full rebuild, archive `eligible_dated_contract_bars_through_latest.csv.gz` and `continuous_latest/` first (`ingest_topup.py` refuses to overwrite).
5. On subsequent forward-test days (`2026-11-30`..`2027-02-26`), pass the combined file to `--dated-bars` and any new daily bar CSVs via repeatable `--new-bars <path>` (`doc/paper/daily_signal_validation.md`).

### (b) Export Strategy Positions to `positions_input.csv`

Exact required header (`doc/paper/daily_signal_validation.md`, `scripts/paper/daily_signal.py:425`):

`as_of,local_symbol,qty,avg_cost`

- Export **only** active `CB`/`CSC` strategy positions from IBKR (exclude any `TEST-` positions). Every row's `as_of` must equal `--as-of`, `local_symbol` must be unique and non-empty, and `qty` must be a signed integer (`+` long, `-` short).
- For a **flat** strategy book, supply the header alone (command form from `doc/paper/daily_signal_validation.md`):

```powershell
$runDate = '2026-11-25'   # UTC publication date (YYYY-MM-DD); update each day
$runDir = "data/paper/runs/$runDate"
New-Item -ItemType Directory -Force -Path $runDir | Out-Null
'as_of,local_symbol,qty,avg_cost' | Set-Content -Encoding ascii "$runDir/positions_input.csv"
```

### (c) Run the three books

Save each traded book's confirmed positions to `data/paper/runs/<date>/<book>/positions_input.csv` using the format above. The main snapshot can also use the legacy run-root path. On 2026-11-25 both snapshots are header-only. On later days, put only D1 fills in its snapshot and only main fills in the main snapshot. Shadow always uses model positions and the CLI rejects `--positions` for it.

```powershell
$runDate = '2026-11-25'
$runDir = "data/paper/runs/$runDate"

# Use this initialization only after confirming both traded books are flat.
foreach ($book in 'main', 'diag_d1') {
    New-Item -ItemType Directory -Force "$runDir/$book" | Out-Null
    'as_of,local_symbol,qty,avg_cost' | Set-Content -Encoding ascii "$runDir/$book/positions_input.csv"
}

./scripts/paper/run_daily.ps1 -RunDate $runDate
# With incremental bars and prepared reconciliation inputs
./scripts/paper/run_daily.ps1 -RunDate $runDate -NewBars 'path/to/daily_bars.csv' -IbkrDir 'path/to/ibkr_inputs'
```

Pass multiple incremental files as a PowerShell array. Perform the Databento top-up separately as in section 4(a). Read `$runDir/run_summary.md` for the three signals, tickets, holdings and reconciliation status. A `positions_mismatch` block suppresses tickets until confirmed executions and modeled positions agree. Shadow's eligibility follows the original entry publication date, with the window running from 2026-11-30 through 2027-02-26 inclusive.

With `-IbkrDir`, provide separate `main/` and `diag_d1/` inputs under that directory. Each holds the book's raw Flex trades, positions, NAV and broker orders using the names in section 5, plus optional TWS trades and contract map. Include `starting_positions.csv`, `context.json`, `marks.csv`, `replay/` and any flat-day `position_dates.csv` needed by section 6. For a multi-day period, include the corresponding period exports and cumulative `signal_log.csv` and `order_ticket.csv` for each book. Include prior GTC ticket rows when reconciling later fills. Otherwise the runner uses today's generated signals and tickets. Scope execution and position records to the corresponding book and verify that NAV evidence covers the same period. The summary reports each book's deviation count or reconciliation error. D1's order reconciliation benchmarks slippage against the original ticket reference close.

### (d) Place main tickets in Paper

For Monday's D1 decision, use the [November 30 checklist](monday_20261130_checklist.md). The pre-open runner resolves the active Databento file through the top-up manifest. Record `DIAG-20261125-CBCSC-FLAT-CSCF7,BUY,2,<broker status>` in the D1 pending-orders snapshot after the close and refresh positions from the broker. A filled FLAT row requires a verified flat position snapshot. Retain that day's snapshots with the audit and use current orders and positions on later dates.

The checklist's Amendment 1 reconciliation can run directly on the single-session API export. For the full replay and P&L workflow, stage the cumulative D1 evidence described below and run `run_daily.ps1 -RunDate 2026-11-30 -IbkrDir <input-root> -ReconcileOnly diag_d1`. The runner includes the recorded FLAT ticket with the staged D1 tickets and leaves the pre-open signal files intact.

The optional API placement workflow uses the standalone trader's `place --yes` command and an interactive confirmation. Keep any future `-Place` switch opt-in. The current `run_daily.ps1` produces tickets and reconciles evidence. See the [paper API operator guide](ib_paper_trader.md).

Verify the dated contracts, exchange, currency, multipliers and quote units in section 2. Set **Order Ref** to the exact `ticket_id`. Main uses MKT instructions near the next paired close. Record `signal_bar_date` and the actual submission and fill timestamps. Shadow tickets are hypothetical.

### D1 diagnostic tickets in Paper

Use `diag_d1/order_ticket.csv`. The first run marks the action as `initial_sync` and the ticket reason as `entry`. It joins the existing shadow target late, using the 2026-11-24 close as the reference. After that, use the daily D1 signal for exits, stops, time exits, rolls and any new entries.

1. Check both dated contracts and quote units in section 2. Place one **LMT GTC** order per ticket in IBKR Paper, using the ticket's side, lot count and `ref_price`. For 2026-11-25, buy 1 CBF7 at 135.0 cents/lb and sell 2 CSCF7 at 1.558 USD/lb.
2. Set **Order Ref** verbatim to the ticket ID for each leg: `DIAG-20261125-CBCSC-A-CBF7` and `DIAG-20261125-CBCSC-B-CSCF7`. If an order remains unfilled at the close of the first session when both legs trade, cancel it and re-quote its unfilled quantity once at the then-current mid, preserving the reference for that same ticket.
3. Carry outstanding orders into the next day's `diag_d1/pending_orders.csv` with columns `ticket_id,side,qty,status`. Use positive remaining lots and `BUY` or `SELL`. Until these orders are terminal, the runner suppresses new D1 tickets. Update positions from confirmed fills, including partials, and verify cancellations before submitting replacements.
4. If main needs CB or CSC, main has priority. Cancel working D1 orders first and confirm their final statuses. Refresh both book snapshots and rerun. Use the D1 flatten tickets and confirm D1 is flat before placing main orders. The runner blocks main tickets while D1 has positions or active orders and suspends D1 strategy tickets while main has priority.

D1 reporting is descriptive and covers fills, slippage versus the reference close, fees, daily P&L and reconciliation deviations. D1's late entry is excluded from the shadow evaluation. See [D1 pre-registration](diagnostic_d1_preregistration.md).

### (e) No-Signal Days: Archive `signal_log.csv`

When `order_ticket.csv` has header only (expected on most days — `~1.6%` 2-week entry odds for `main`):

```powershell
Import-Csv "$runDir/main/signal_log.csv"   | Select-Object run_date,version,bar_date,z,action,block_reason,z_distance_to_entry,johansen_pass,halflife_pass
Import-Csv "$runDir/shadow/signal_log.csv" | Select-Object run_date,version,bar_date,z,action,block_reason,z_distance_to_entry,johansen_pass,halflife_pass
```

Archive both `$runDir/main/signal_log.csv` and `$runDir/shadow/signal_log.csv` (keeping `block_reason` and `z_distance_to_entry`) and append new daily rows to `data/paper/cumulative/signal_log.csv`. Archive the D1 signal and tickets with the D1 reconciliation inputs.

---

## 5. Daily Evidence Export

Export **one account at a time** (`DU...` paper only), with each section in a separate CSV file with headers (`doc/paper/ibkr_field_mapping.md`).

1. **Single-day Activity Flex export every day**:
   - Set `FromDate == ToDate == <YYYY-MM-DD>` on every daily run (`verify in TWS/Client Portal` Activity Flex Query configuration).
   - **Why single-day**: IBKR documents `OrderReference` availability for single-day Flex queries (multi-day exports can drop `Order Ref`), and `ibkr_mapping.py nav` rejects multi-day `Change in NAV` statements (`FromDate != ToDate`).
2. **Activity Flex Query field definitions** (`doc/paper/ibkr_field_mapping.md`):
   - **Trades** (`flex_trades_raw.csv`, `LevelOfDetail=EXECUTION`; resolve busts/cancels/corrects first): `IBExecID` / `ExecID`, `IBOrderID` / `OrderID`, `OrderReference`, `DateTime` (or `TradeDate` and `TradeTime`), `Local Symbol` / `Symbol` (plus `Conid` if needed), `Expiry` / `Expiration` / `LastTradingDay`, `Multiplier`, `Buy/Sell`, `Quantity`, `TradePrice`, `IBCommission`, `IBCommissionCurrency`, `CurrencyPrimary`, `LevelOfDetail`, `TransactionType`.
   - **Open Positions** (`flex_positions_raw.csv`, `LevelOfDetail=SUMMARY`; omit lot/subtotal rows): `ReportDate` / `As Of`, `Local Symbol` / `Symbol` (or `Conid` + `Expiry`), `Quantity` / `Position`, `Side` (`Long`/`Short`), `CostBasisPrice` / `Average Cost`, `LevelOfDetail`. For completely flat days with zero rows, add the date (`YYYY-MM-DD`) to `position_dates.csv` (`date` header).
   - **Change in NAV** (`flex_nav_raw.csv`, single day): `FromDate`, `ToDate` / `ReportDate`, `EndingValue`, `DepositsWithdrawals` / `Internal Cash Transfers` / `IncomingOutgoingTransfers`, `Base Currency` / `FunctionalCurrency`.
   - **Orders (cancels / rejects / inactive)** (`broker_orders_raw.csv`, exported separately because execution reports omit unfilled orders): `OrderID` / `IBOrderID`, `OrderReference`, `Status` / `OrderStatus`, `WhyHeld`, `ErrorText` / `ErrorMessage`, `OrderTime` / `OrderPlacementTime` / `Submitted DateTime`. On days with zero orders, keep a header-only CSV (`OrderID,OrderReference,Status,OrderTime,WhyHeld,ErrorText`).
3. **TWS Trade Log supplement** (`tws_trades_raw.csv`):
   - Export daily from TWS Trade Log (`verify in TWS/Client Portal`), choosing **Extended Form**, **ID** (confirm it identifies an execution), and **Local Symbol** options (`doc/paper/ibkr_field_mapping.md`). Keep separate executions even when price and size match.
4. **Screenshots of rejects**:
   - Capture a screenshot immediately on any rejected, cancelled, or `WhyHeld` order (masking/cropping any account ID) because IBKR CSV exports can omit rejection text or placement timestamps (`doc/paper/ibkr_field_mapping.md`).
5. **Per-day folder layout and file naming** (all under gitignored `data/paper/`):

```text
data/paper/
  runs/
    YYYY-MM-DD/
      positions_input.csv
      main/{positions_input.csv, pending_orders.csv, signal_log.csv, order_ticket.csv}
      shadow/{signal_log.csv, order_ticket.csv}
      diag_d1/{positions_input.csv, pending_orders.csv, signal_log.csv, order_ticket.csv}
      run_summary.md
      raw_ibkr/
        flex_trades_raw.csv
        flex_positions_raw.csv
        flex_nav_raw.csv
        broker_orders_raw.csv
        tws_trades_raw.csv
        contract_map.csv          # optional: conid,symbol,expiry,local_symbol,multiplier
      evidence/
        paper_mode_check.txt
        screenshots/              # paper_mode.png, cme_perms.png, mkt_data.png, reject_*.png
      mapped/
        {fills.csv, tws_fills.csv, orders.csv, positions.csv, nav.csv}
  cumulative/
    {signal_log.csv, order_ticket.csv, starting_positions.csv, position_dates.csv, marks.csv, context.json}
    {fills.csv, orders.csv, positions.csv, nav.csv}
    replay/{context.json, signal_log.csv, actual_transactions.csv, actual_daily_union.csv}
    reconcile/YYYY-MM-DD/
      {reconciliation_report.md, step_deviations.csv, daily_position_diff.csv, daily_pnl_diff.csv, execution_exposure.csv, order_reconciliation.csv}
```

---

## 6. Daily Reconciliation Commands (T-C) and Same-Period Replay

### 6.1 Normalize Daily Broker Exports (`ibkr_mapping.py`)

Commands match `doc/paper/reconciliation_validation.md` (`--source-timezone` required for naive timestamps):

```powershell
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
$runDate = '2026-11-25'
$raw = "data/paper/runs/$runDate/raw_ibkr"
$map = "data/paper/runs/$runDate/mapped"
New-Item -ItemType Directory -Force -Path $map | Out-Null
$tz = 'America/New_York'

& $py scripts/paper/ibkr_mapping.py flex "$raw/flex_trades_raw.csv" "$map/fills.csv" --source-timezone $tz
& $py scripts/paper/ibkr_mapping.py tws "$raw/tws_trades_raw.csv" "$map/tws_fills.csv" --source-timezone $tz
& $py scripts/paper/ibkr_mapping.py orders "$raw/broker_orders_raw.csv" "$map/orders.csv" --source-timezone $tz
& $py scripts/paper/ibkr_mapping.py positions "$raw/flex_positions_raw.csv" "$map/positions.csv"
& $py scripts/paper/ibkr_mapping.py nav "$raw/flex_nav_raw.csv" "$map/nav.csv" --default-currency USD
```

- Add `--contract-map "$raw/contract_map.csv"` if `Local Symbol` is missing, `--as-of $runDate` if Open Positions / NAV omits dates, and `--commission-sign cost|cash-flow` only if sign differs from Flex (`cash-flow`) or TWS (`cost`).
- On Day 1, copy each mapped CSV (and `signal_log.csv` / `order_ticket.csv`) into `data/paper/cumulative/`; on later days, append data rows only (skip headers) and deduplicate `fills.csv` by `exec_id`. Header-only `fills.csv` and `orders.csv` are valid on zero-trade days.

### 6.2 Prepare Same-Period Replay, Context, and Marks

Per `doc/paper/reconciliation_validation.md` ("Supply a same-period paper replay"):

1. Run the strategy replay upstream over the exact evaluation dates using the **exact same**:
   - market-data snapshot (`data_sha256`),
   - active strategy config (`config_sha256` of `src/config/paper/main.json`),
   - warm-up (`warmup_start`, `warmup_bars: 199`), and
   - starting inventory (`starting_positions.csv` — header-only for a flat start, or rows with `as_of` strictly `< evaluation_start`).
2. Compute `starting_snapshot_sha256` (`doc/paper/reconciliation_validation.md`):

```powershell
& $py -c "from scripts.paper.reconcile_ibkr import snapshot_sha256; print(snapshot_sha256('data/paper/cumulative/starting_positions.csv'))"
```

3. Write identical `context.json` files in `data/paper/cumulative/` and `data/paper/cumulative/replay/` with all 8 required keys (`evaluation_start`, `evaluation_end`, `warmup_start`, `warmup_bars`, `starting_snapshot_sha256`, `initial_equity`, `data_sha256`, `config_sha256`), plus `replay/signal_log.csv`, `replay/actual_transactions.csv` (`date,contract,signed_qty,price,fee,reason` + optional `ticket_id,pair,source_signal_date,slippage,financing`), and `replay/actual_daily_union.csv` (`date,net_pnl,equity`).
4. Build `marks.csv` (`date,local_symbol,close,multiplier`) from the same dated market data covering every carried, roll (`OLD`/`NEW`), and `TEST-` contract (including a pre-window close for any starting inventory, and explicit carried-forward marks on market closures).

### 6.3 Run `reconcile_ibkr.py`

Command pattern from `doc/paper/reconciliation_validation.md`:

```powershell
$c = 'data/paper/cumulative'
$out = "$c/reconcile/$runDate"
& $py scripts/paper/reconcile_ibkr.py `
  --signals "$c/signal_log.csv" --tickets "$c/order_ticket.csv" `
  --fills "$c/fills.csv" --orders "$c/orders.csv" `
  --positions "$c/positions.csv" --nav "$c/nav.csv" `
  --start-positions "$c/starting_positions.csv" --position-dates "$c/position_dates.csv" `
  --context "$c/context.json" --replay "$c/replay" --marks "$c/marks.csv" `
  --trade-timezone $tz --out $out
Get-Content "$out/reconciliation_report.md" -Encoding UTF8
```

- Optional flags (`scripts/paper/reconcile_ibkr.py`): `--version main|shadow` (default `main`), `--currency USD`, `--fee 2` (default `$2`/contract/side), `--slippage-bps 0`.

### 6.4 How to Read Deviation Categories (`step_deviations.csv`)

| `category` | Typical `code` values (`scripts/paper/reconcile_ibkr.py`) | Meaning & Action |
|---|---|---|
| `data` | `context_mismatch`, `missing_signal`, signal field diff (`z`/`beta`/etc.), `context_data_sha256`, `context_config_sha256`, `ticket_without_signal`, `multiplier`, `missing_mark_or_multiplier`, `missing_broker_nav`, `missing_broker_snapshot`, `replay_transaction_missing_or_ambiguous`, `replay_pnl_integrity`, `replay_equity_integrity` | Input/snapshot/mark/replay integrity mismatch. **`context_mismatch` suppresses numerical strategy-vs-replay deltas and slippage benchmarks.** Fix missing marks/snapshots/hashes first. |
| `timing` | `bar_date`, `signal_bar_date`, `execution_date`, `submission_date`, `outside_replay_calendar` | Date/calendar mismatch between signal, ticket, submission, execution, and replay fill date. Verify `--source-timezone` and `--trade-timezone` and check D+1 fill date. |
| `sizing` | `target_qty_*`, `current_qty_*`, `ticket_delta_*`, `unexpected_ticket_*`, `entry_contract`, `roll_contract_delta_*`, `replay_contract_or_side`, `replay_order_qty` | Ticket contract, side, or lot count disagrees with signal or replay. Check `positions_input.csv` and sizing rule. |
| `execution` | `zero_fill`, `partial_fill`, `overfill`, `one_leg`, `uneven_fill`, `incomplete_group`, `rejection_or_cancellation`, `execution_slippage`, `fill_contract_side_currency_or_multiplier`, `non_strategy_version`, `replay_transaction_without_ticket` | Broker execution differed from ticket (`execution_exposure.csv` and `order_reconciliation.csv` give leg residuals and VWAP slippage). |
| `fees` | `missing_commission`, `commission_difference` | Missing broker commission or commission differing from `--fee` (`$2`/side) by > `$0.01`. Check Flex vs TWS `--commission-sign`. |
| `unexplained` | `unmatched_order_reference`, `broker_position_residual`, `broker_pnl_residual`, `broker_equity_residual` | Execution lacks a valid `OrderReference`/`ticket_id` (lands in `unattributed`), or broker position / NAV disagrees with fill-derived books (`strategy + manual + unattributed`) + external flows by > `$0.01`. Investigate immediately. |

---

## 7. Handling Partial Fills, Rejects, and One-Leg Fills

**Golden rule: Never let positions be assumed from submissions.** Only confirmed **executions** update inventory (`doc/paper/reconciliation_validation.md`, `doc/paper/audit_and_candidate.md` §2).

1. **Partial fill** (some contracts fill, remainder cancels/expires):
   - **Record**: all partial execution rows (`flex_trades_raw.csv` + `tws_trades_raw.csv`), final order status (`broker_orders_raw.csv`), and **only actual filled qty** in next day's `positions_input.csv`. Expect `daily_signal.py` to log `positions_mismatch` and suppress new tickets until resolved.
   - **Do NOT**: enter target ticket qty into `positions_input.csv` or manually fake flat/balanced rows.
2. **Reject or cancellation** (`zero_fill`):
   - **Record**: immediate screenshot of the reject/error popup (account ID masked), plus `Status`, `WhyHeld`, `ErrorText`, and submission time in `broker_orders_raw.csv`.
   - **Do NOT**: update positions. A rejected entry stays flat; a rejected exit or roll leaves the prior dated position open (`doc/paper/reconciliation_validation.md`).
3. **One-leg fill** (naked exposure — one leg fills, other leg rejects/stays unfilled):
   - **Record**: the filled leg's execution, the unfilled leg's order-status/reject screenshot, and inspect `execution_exposure.csv` (`classification=one_leg`) and `daily_position_diff.csv` (which explicitly shows naked residual exposure or remaining `OLD`/`NEW` roll legs).
   - **Do NOT**: run blind exit scripts, ignore the naked leg, edit `positions_input.csv` to pretend the spread is hedged, or place an unreferenced repair trade without a documented `Order Ref` (and never reuse an old `ticket_id` for a different order). Coordinate with Pu on the risk decision to flatten or complete the leg and record every fill.

---

## 8. Privacy

- **Never** paste IBKR account IDs (`DU...`, `U...`, `F...`, `I...`), usernames, passwords, `.env`, `src/config/tws.json`, or Databento API keys (`db-...`) into repo files, commits, screenshots, or chat.
- Keep all raw/mapped IBKR files and evidence strictly inside gitignored `data/paper/`.
- **Reconciler/mapper redaction** (`scripts/paper/ibkr_mapping.py:15, 125-138`): `ibkr_mapping.py` drops account columns (`Account`, `AccountId`, `ClientAccountID`, `AccountAlias`, etc.), requires one account per input file, and redacts any account column values plus regex-matched IBKR IDs (`\b(?:DU|U|F|I)\d{5,}\b`) to `[redacted]` across all retained strings (including `why_held` and `error_text`).
- **Databento key handling** (`scripts/paper/databento_topup.py:78`): reads the API key from hidden terminal input (`getpass`) in memory only and never writes it to disk.
