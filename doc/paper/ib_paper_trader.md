# IBKR paper order and export guide

## One-time setup

Run PowerShell from the repository root. Install the client into the paper environment.

```powershell
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
& $py -m pip install ib_async
```

Log in to TWS in Paper Trading mode. Open **Global Configuration > API > Settings**, enable **ActiveX and Socket Clients**, set **Socket port** to **7497**, untick **Read-Only API**, and add **127.0.0.1** to **Trusted IPs**. Set **Master API Client ID** to **77** to receive other clients' order and commission activity during export. For manual-order management, enable **Use negative numbers to bind automatic orders**. The script accepts paper ports 7497 and 4002 and requires a single managed `DU` account. TWS handles login. [IBKR API setup](https://interactivebrokers.github.io/tws-api/initial_setup.html) [IBKR order binding](https://interactivebrokers.github.io/tws-api/modifying_orders.html)

## Daily sequence

The paper account has no real-time CME dairy subscription. The trader tries
live data first, then requests IBKR delayed data when live quotes are
unavailable. Midpoints use the received bid and ask, which may be up to
15 minutes stale. The audit records “delayed quote used” with the IBKR data
type and receipt timestamp. After subscribing, verify live data in TWS and
set `allow_delayed_quotes` to `false` in `src/config/paper/automation.json`
to require live quotes for automated placement, manual requotes and midpoint flattening.

Set the run date and book. Prepare the dated bars and both books' `positions_input.csv` snapshots as in the [paper runbook](ibkr_runbook.md). Keep each book's original ticket, signal, and position input together, including any GTC tickets that may fill in a later session.

```powershell
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
$runDate = '2026-11-25'
$runDir = "data/paper/runs/$runDate"
$book = 'diag_d1'
$bookDir = "$runDir/$book"
$tickets = "$bookDir/order_ticket.csv"
$trader = 'scripts/paper/ib_paper_trader.py'

./scripts/paper/run_daily.ps1 -RunDate $runDate
& $py -B $trader preview --tickets $tickets
& $py -B $trader place --tickets $tickets --yes

# After the trading session
& $py -B $trader export --run-dir $runDir
```

Inspect previews for the actions, quantities, quotes, exchange tick rounding and duplicate status. The rounded column is in the API's quoted units. Enter `yes` interactively after reviewing the orders in `place`. The script compares the broker's positions against the book's input snapshot plus executions linked to those tickets. It records submission intent before sending each order. If an operation stops before a clear acknowledgement, inspect TWS and `ibkr_paper.jsonl` in the ticket directory before acting on that ticket again. A hard process stop may leave `.ibkr_paper.lock`; verify the recorded process has stopped before removing that file.

The export puts executions, order states, positions, NetLiquidation, position dates and contract data in `$runDir/ibkr`. It covers the paper account and the order and execution history visible to the connected client. Missing commissions appear as blanks and are flagged by reconciliation. Archive daily exports and use Flex or TWS evidence for periods outside the API window or details omitted by TWS.

For reconciliation, stage each book's records in `$runDir/ibkr_inputs/main` and `$runDir/ibkr_inputs/diag_d1`. Use the API export filenames and retain each book's `starting_positions.csv`, `context.json`, `marks.csv`, `replay/` and original `signal_log.csv` and `order_ticket.csv` there. Scope raw executions, orders and positions to the intended book and supply matching dated NAV evidence as described in the [paper runbook](ibkr_runbook.md). Keep prior snapshots and executions when reconciling a multi-day window. If the entire account export belongs to D1, these commands stage it alongside D1's reconciliation inputs and run the runner.

```powershell
$ibkrDir = "$runDir/ibkr_inputs"
New-Item -ItemType Directory -Force "$ibkrDir/diag_d1" | Out-Null
Copy-Item "$runDir/ibkr/*.csv" "$ibkrDir/diag_d1/"
Copy-Item "$bookDir/signal_log.csv","$bookDir/order_ticket.csv" "$ibkrDir/diag_d1/"
# Supply the book-specific reconciliation inputs described above before running.
./scripts/paper/run_daily.ps1 -RunDate $runDate -IbkrDir $ibkrDir
```

## November 30 Amendment 1

Use the [Monday checklist](monday_20261130_checklist.md) for the close decision. The November 25 CB midpoint requote has already been used. If the same mapped CB order still has zero fills, use `flatten --preview`, then `flatten --yes` with client ID 0 and the run directory for D1. Type `yes` at the prompt after verifying the session. The command confirms CB cancellation and zero fills before sending a single BUY 2 CSCF7 LMT DAY at the quoted midpoint rounded to the 0.001 tick. A CB fill, a position other than short two CSCF7, an existing FLAT ticket, or a missing two-sided quote stops the workflow. If cancellation succeeds and submission cannot be confirmed, use TWS and the audit with Pu to resolve the remaining short.

`ibkr_paper.jsonl` records the quote, timestamps, cancel and submit results. `flatten_ticket.csv` preserves the midpoint and limit for reconciliation. Acknowledgement leaves the BUY order working until it fills or expires. Run the checklist's offline reconciliation against the closing export to verify quantities, executions and any residual CSC exposure.

## November 25 mobile orders (historical procedure)

The mobile orders lack Order Ref. At dispatch, CSC had filled 1 of 2 sell lots and CB had filled 0 of 1 buy lot. Confirm current quantities and obtain the permanent IDs in TWS or `broker_orders_raw.csv` from an initial export. Fill in the two values interactively. Use permanent IDs for manual orders, because binding can assign new API order IDs.

```powershell
$manual = "$bookDir/manual_order_map.csv"
$cbRef = 'DIAG-20261125-CBCSC-A-CBF7'
$cscRef = 'DIAG-20261125-CBCSC-B-CSCF7'
$cbPermId = Read-Host 'CBF7 BUY permanent ID'
$cscPermId = Read-Host 'CSCF7 SELL permanent ID'
'ticket_id,perm_id', "$cbRef,$cbPermId", "$cscRef,$cscPermId" | Set-Content -Encoding ascii $manual
& $py -B $trader preview --tickets $tickets --manual-map $manual
```

Both tickets should show as duplicates while their original orders are working. Keep the original flat position input alongside these tickets. The trader accounts for the CSC partial fill through the manual map. At the close of the first session when both legs traded, run only the commands for legs that still have an unfilled remainder. Enter `yes` at each prompt.

```powershell
& $py -B $trader requote --tickets $tickets --ticket-id $cbRef --mid --manual-map $manual --client-id 0 --yes
& $py -B $trader requote --tickets $tickets --ticket-id $cscRef --mid --manual-map $manual --client-id 0 --yes
& $py -B $trader export --run-dir $runDir --manual-map $manual
```

Client ID 0 lets TWS bind the selected manual order. Binding can change its exchange queue priority. If TWS fails to bind a mobile order or a two-sided quote is unavailable, stop and check the original order in TWS. Requote waits for cancellation acknowledgement, verifies the last fill count and sends the outstanding lots once under the `-R1` reference. Export and reconciliation link that replacement back to the original ticket. [IBKR order binding](https://interactivebrokers.github.io/tws-api/modifying_orders.html)

To cancel a still-working replacement, run the following with its actual ticket ID and the client ID that placed it.

```powershell
& $py -B $trader cancel --run-dir $bookDir --ticket-id "$cscRef-R1" --client-id 0 --yes
```
