# Monday, November 30, 2026 · CB/CSC paper D1

## Before the open

Verify the paper account shows −2 CSCF7, zero CB, and the mapped CBF7 BUY 1 GTC still working with zero fills. Confirm main is flat. Recheck those assumptions before using the snapshots below.

```powershell
Set-Location 'C:\Users\25408\orca\commodities_statistical_arb'
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
$run = 'data/paper/runs/2026-11-30'
$book = "$run/diag_d1"
$map = 'data/paper/runs/2026-11-25/ibkr/manual_order_map.csv'
$trader = 'scripts/paper/ib_paper_trader.py'
$start = & $py -B scripts/paper/ingest_topup.py --last-date
if ($LASTEXITCODE) { throw 'Could not resolve the top-up seam' }
$scope = @('--start', $start, '--end', '2026-11-30')
& $py -B scripts/paper/databento_topup.py --quote @scope
if ($LASTEXITCODE) { throw 'Databento quote failed' }
# Review the four requests and the total. Proceed after a successful quote within USD 2.
& $py -B scripts/paper/databento_topup.py --execute @scope
if ($LASTEXITCODE) { throw 'Databento download failed' }
# Use the exceptions below after confirming both dairy closures in the session history.
& $py -B scripts/paper/ingest_topup.py @scope --closed-date 2026-11-26 --closed-date 2026-11-27
if ($LASTEXITCODE) { throw 'Top-up ingest failed' }
New-Item -ItemType Directory -Force "$run/main",$book | Out-Null
'as_of,local_symbol,qty,avg_cost' | Set-Content -Encoding ascii "$run/main/positions_input.csv"
'as_of,local_symbol,qty,avg_cost','2026-11-30,CSCF7,-2,31647.04' | Set-Content -Encoding ascii "$book/positions_input.csv"
'ticket_id,side,qty,status','DIAG-20261125-CBCSC-A-CBF7,BUY,1,Submitted' | Set-Content -Encoding ascii "$book/pending_orders.csv"
.\scripts\paper\run_daily.ps1 -RunDate 2026-11-30
```

## At the dairy close

About 15 minutes before the close, confirm the session time and both legs traded in TWS. Check CB PermID `697772767`. A full CB fill establishes D1. Refer any partial fill to Pu. With zero CB fills, preview, then confirm at the close while a current CSC bid and ask are available. Type `yes` when prompted.

```powershell
& $py -B $trader flatten --run-dir $book --manual-map $map --client-id 0 --preview
& $py -B $trader flatten --run-dir $book --manual-map $map --client-id 0 --yes
```

## After the close

```powershell
& $py -B $trader export --run-dir $book --manual-map $map
if ($LASTEXITCODE) { throw 'Paper export failed' }
& $py -B scripts/paper/diagnostic_flatten.py --run-dir $book
```

When the export confirms FLAT filled and both legs are flat, refresh D1's snapshots for the next signal run. Use a header-only positions CSV for the verified flat book and retain the terminal FLAT row `DIAG-20261125-CBCSC-FLAT-CSCF7,BUY,2,Filled` in that session's pending CSV. Record actual residual lots if FLAT fills partially or expires.

Send the coordinator the top-up manifest, pre-open run summary, redacted quote and cancel/submit audit, closing orders and executions, and the Amendment 1 reconciliation JSON. Include residual lots and any discrepancies.
