# IBKR Paper reconciliation validation

The fixture extracts the CBCSC spread trade from corrected_v3 `v1_control/CBCSC`. The window runs from 2024-12-19 through 2025-01-28 and includes the CBG5 to CBH5 and CSCG5 to CSCH5 rolls. The fixture retains the dated replay transactions and union-calendar equity, including the $2 commission on each contract side. Execution dates, prices, quantities and costs come from `actual_transactions.csv`. The expected equity comes from `actual_daily_union.csv`. Dated marks use `actual_daily_marks.csv` and transaction closes. The broker timestamps, order IDs, order status, snapshots and NAV export format are synthetic. Signal rows adapt the associated historical decision audit, with synthetic roll signal rows to match the paper schema.

## Run the reconciliation tests

From the repository root in PowerShell:

```powershell
$py = 'C:/Users/25408/miniconda3/envs/statarb/python.exe'
& $py -m unittest discover -s tests/paper -p test_reconcile.py -v
```

| Case | Checked result |
| --- | --- |
| Exact match | Historical position, daily P&L and both equity series match within $0.01. Closing strategy equity is $9,739,954. A fully filled ticket split across two executions aggregates correctly, repeated execution records are deduplicated, and both export maps produce equivalent fills. The existing `compare_replication_outputs.py` verifies that all seven report files are identical on repeat execution. |
| Partial fill | Final CBH5 SELL 66 receives 30. The report shows 36 CBH5 long remaining and flags an uneven two-leg exit. The paper account saves $72 in fees on the date. |
| Rejected orders | Both exit orders reject. The account remains long 66 CBH5 and short 81 CSCH5 despite the planned exit. The audit preserves redacted rejection text. |
| One leg fills | CBH5 closes while the other order has no execution. A naked short 81 CSCH5 remains and the expected replay position is flat. |
| Price difference | Changing the 66-contract CB entry by 0.025 produces $330 adverse execution slippage and a $330 reduction in final equity. |
| Manual order | A same-contract TEST- round trip contributes −$9 to broker equity including commissions, with zero change to strategy equity. |
| Price-unit fixtures | Three CB export forms normalize to 135 cents with a $200 point value and $27,000 per-contract notional. CSC, ZO and a native MES TEST fill retain the expected economics. Ambiguous or conflicting inputs fail, and a dated contract-map override and the redacted inspector are exercised. |
| Mixed CB exports | Reconciliation with a mix of USD and cents trade prices matches the historical replay and retains the per-fill detection in `fill_price_audit.csv`. |

## Run the fixture through both CLIs

```powershell
$py = 'C:/Users/25408/miniconda3/envs/statarb/python.exe'
$f = 'tests/paper/fixtures'
$w = Join-Path ([IO.Path]::GetTempPath()) ('ibkr-reconciliation-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $w | Out-Null
$tz = 'America/New_York'
& $py scripts/paper/ibkr_mapping.py flex "$f/flex_trades.csv" "$w/fills.csv" --source-timezone $tz --trade-timezone $tz --marks "$f/marks.csv"
& $py scripts/paper/ibkr_mapping.py tws "$f/tws_trades.csv" "$w/tws_fills.csv" --source-timezone $tz --trade-timezone $tz --marks "$f/marks.csv"
& $py scripts/paper/ibkr_mapping.py orders "$f/broker_orders.csv" "$w/orders.csv" --source-timezone $tz
& $py scripts/paper/ibkr_mapping.py positions "$f/flex_positions.csv" "$w/positions.csv"
& $py scripts/paper/ibkr_mapping.py nav "$f/flex_nav.csv" "$w/nav.csv" --default-currency USD
& $py scripts/paper/reconcile_ibkr.py `
  --signals "$f/signal_log.csv" --tickets "$f/order_ticket.csv" `
  --fills "$w/fills.csv" --orders "$w/orders.csv" `
  --positions "$w/positions.csv" --nav "$w/nav.csv" `
  --start-positions "$f/starting_positions.csv" --position-dates "$f/position_dates.csv" `
  --context "$f/context.json" --replay "$f/replay" --marks "$f/marks.csv" `
  --trade-timezone $tz --out "$w/report"
Get-Content "$w/report/reconciliation_report.md" -Encoding UTF8
```

## Supply a same-period paper replay

Run the strategy replay upstream with the exact market-data snapshot, active strategy configuration, warm-up observations and starting inventory used for the paper period. Produce independent context files from the paper and replay runs. Offline reconciliation compares that metadata and the logged signals. The reconciliation command consumes a prepared replay and checks its ledger arithmetic.

| Input | Contract |
| --- | --- |
| `--signals`, `--tickets` | Daily append-only logs with the fixed signal and ticket schemas. `--version main` is the default traded version. Shadow signals are compared against shadow replay signals if present. Executed tickets for a different version are flagged and booked to unattributed account P&L. |
| `--start-positions` | The `as_of,local_symbol,qty,avg_cost` snapshot preceding the window. Include only initial strategy inventory. The initial mark of each carried contract comes from the latest supplied dated close before the window. |
| `--context` and replay `context.json` | Both contain `evaluation_start,evaluation_end,warmup_start,warmup_bars,starting_snapshot_sha256,initial_equity,data_sha256,config_sha256`. Start and end are inclusive replay dates. Use actual data/config fingerprints from the two runs and use the same fingerprint convention as the main signal log. Compute the snapshot hash with `python -c "from scripts.paper.reconcile_ibkr import snapshot_sha256; print(snapshot_sha256('positions_input.csv'))"`. The snapshot hash normalizes CRLF to LF. A context mismatch flags a data deviation and suppresses numerical strategy-to-replay deltas and slippage benchmarks. |
| Replay `signal_log.csv` | Independent replay output in the shared signal schema, keyed by run date, version and pair. |
| Replay `actual_transactions.csv` | Dated transaction output from the roll-v2 ledger or an equivalent adapter. Requires `date,contract,signed_qty,price,fee,reason`. Supply `ticket_id` and `pair` when transactions otherwise share a date/contract/side. Also accepts `source_signal_date,slippage,financing`. The latter two are separate monetary costs if supplied. |
| Replay `actual_daily_union.csv` | The dated union-calendar ledger output with `date,net_pnl,equity`. For multiple pairs, supply a coherent consolidated account curve and include the pair in replay transaction rows. The replay daily output is checked against marked executions and starting equity. |
| `--marks` | `date,local_symbol,close,multiplier` from the same dated market data, including OLD/NEW, off-front and manual contracts that actually carry risk. Include a previous raw mark for starting positions. On a known market closure carry forward the prior same-contract mark explicitly. A missing mark leaves affected P&L blank and creates a data deviation. |
| `--positions`, `--position-dates` | Each dated snapshot is a complete broker view, so an absent contract means zero on known snapshot dates. The optional `date` file identifies valid days when the entire account was flat and no positions rows were exported. |
| `--nav`, `--orders`, `--fills` | Use the mapped schema. For meaningful attribution, start the window without pre-existing manual/unattributed inventory or account activity outside the supplied broker files. |

## Handle incomplete execution

The daily position ledger updates only from executions. Submissions, rejects and cancellations alone leave inventory unchanged. Aggregate each ticket's executions by quantity and VWAP for order comparisons. Apply each execution on its own date for inventory and P&L, including fills that arrive after the intended date. An execution with an incorrect dated contract or side still changes the actual inventory and appears as an execution deviation.

Mark carry in its OLD dated contract, apply exits in OLD, account for explicit OLD close and NEW open on a roll, then open new entries in NEW. Each transaction contributes its signed quantity times its own dated close minus its fill price times the multiplier. This is additive within each contract and prevents a roll price gap from becoming P&L. An unfilled roll order leaves the resulting OLD or NEW inventory outstanding.

`fill_price_audit.csv` lists the detected basis and both per-contract notionals for each deduplicated execution in the reconciliation window. The Markdown report counts executions by basis. Reconciliation rechecks the detection and requires both notionals to match within $0.01. Older normalized files remain readable and are reported as `legacy_unverified` because they lack the raw audit inputs.

`execution_exposure.csv` shows signed requested and filled deltas for incomplete groups and the residual versus fully executed intent. A one-leg flag means at least one leg executed and another received zero. Uneven fractional completion and entirely unfilled groups have their own flags. `daily_position_diff.csv` shows actual signed strategy exposure and the intended replay position by dated contract, including residual holdings after subsequent orders. Use those rows to identify whether residual risk is a naked leg, an OLD contract left open, or positions held in both OLD and NEW.

The default fee benchmark is $2 per contract per side. `--fee` changes the fee comparator. Actual P&L uses the broker commission. `--slippage-bps` shifts the execution benchmark adversely from the replay transaction price, with zero as the default. The order report shows signed adverse slippage cost relative to that benchmark. The upstream replay's own costs and price assumptions determine replay equity. Broker NAV is tested against the three fill-derived books plus mapped external flows.
