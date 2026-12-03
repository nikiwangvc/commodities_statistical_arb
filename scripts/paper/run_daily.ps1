[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$RunDate,
    [string[]]$NewBars,
    [string]$IbkrDir,
    [ValidateSet('main', 'diag_d1')]
    [string]$ReconcileOnly
)

$ErrorActionPreference = 'Stop'
[void][datetime]::ParseExact($RunDate, 'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture)
$py = 'C:\Users\25408\miniconda3\envs\statarb\python.exe'
$tz = 'America/New_York'
$incremental = @()
foreach ($path in $NewBars) {
    $incremental += @('--new-bars', (Resolve-Path -LiteralPath $path).Path)
}
if ($IbkrDir) { $IbkrDir = (Resolve-Path -LiteralPath $IbkrDir).Path }

function Invoke-PaperPython {
    param([string]$Script, [string[]]$Arguments)
    & $py -B "scripts/paper/$Script.py" @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Script exited with code $LASTEXITCODE" }
}

function Invoke-BookReconciliation {
    param([string]$Book)
    $inputDir = Join-Path $IbkrDir $Book
    $mapped = "$runDir/$Book/mapped"
    New-Item -ItemType Directory -Force -Path $mapped | Out-Null
    $map = @()
    if (Test-Path -LiteralPath "$inputDir/contract_map.csv") {
        $map = @('--contract-map', "$inputDir/contract_map.csv")
    }
    $fillMap = $map
    $mappingHelp = & $py -B scripts/paper/ibkr_mapping.py --help
    if ($LASTEXITCODE -ne 0) { throw 'Unable to inspect IBKR mapping options' }
    if ($mappingHelp -match '--marks') {
        $fillMap += @('--marks', "$inputDir/marks.csv", '--trade-timezone', $tz)
    }
    $manualMap = @()
    if (Test-Path -LiteralPath "$inputDir/manual_order_map.csv") {
        $manualMap = @('--manual-map', "$inputDir/manual_order_map.csv")
    }
    $tradeMode = 'flex'
    $tradeFile = "$inputDir/flex_trades_raw.csv"
    if (Test-Path -LiteralPath "$inputDir/ib_api_executions.csv") {
        $tradeMode = 'ib_api'
        $tradeFile = "$inputDir/ib_api_executions.csv"
    }
    Invoke-PaperPython ibkr_mapping (@($tradeMode, $tradeFile, "$mapped/fills.csv", '--source-timezone', $tz) + $fillMap + $manualMap)
    Invoke-PaperPython ibkr_mapping (@('orders', "$inputDir/broker_orders_raw.csv", "$mapped/orders.csv", '--source-timezone', $tz) + $manualMap)
    Invoke-PaperPython ibkr_mapping (@('positions', "$inputDir/flex_positions_raw.csv", "$mapped/positions.csv", '--as-of', $RunDate) + $map)
    Invoke-PaperPython ibkr_mapping (@('nav', "$inputDir/flex_nav_raw.csv", "$mapped/nav.csv", '--as-of', $RunDate, '--default-currency', 'USD'))
    if (Test-Path -LiteralPath "$inputDir/tws_trades_raw.csv") {
        Invoke-PaperPython ibkr_mapping (@('tws', "$inputDir/tws_trades_raw.csv", "$mapped/tws_fills.csv", '--source-timezone', $tz) + $fillMap + $manualMap)
    }
    $signals = "$inputDir/signal_log.csv"
    $tickets = "$inputDir/order_ticket.csv"
    if (!(Test-Path -LiteralPath $signals)) { $signals = "$runDir/$Book/signal_log.csv" }
    if (!(Test-Path -LiteralPath $tickets)) { $tickets = "$runDir/$Book/order_ticket.csv" }
    $flattenTicket = "$runDir/$Book/flatten_ticket.csv"
    if ($Book -eq 'diag_d1' -and (Test-Path -LiteralPath $flattenTicket)) {
        if (!(Test-Path -LiteralPath "$inputDir/order_ticket.csv")) {
            throw 'Stage the cumulative D1 ticket CSV, including the original GTC tickets.'
        }
        $rows = @(Import-Csv $tickets)
        $flat = Import-Csv $flattenTicket
        if (!($rows | Where-Object ticket_id -eq $flat.ticket_id)) {
            $rows += $flat
        }
        $tickets = "$mapped/order_ticket.csv"
        $rows | Export-Csv -NoTypeInformation -Encoding utf8 $tickets
    }
    $arguments = @(
        '--signals', $signals, '--tickets', $tickets,
        '--fills', "$mapped/fills.csv", '--orders', "$mapped/orders.csv",
        '--positions', "$mapped/positions.csv", '--nav', "$mapped/nav.csv",
        '--start-positions', "$inputDir/starting_positions.csv",
        '--context', "$inputDir/context.json", '--replay', "$inputDir/replay",
        '--marks', "$inputDir/marks.csv", '--trade-timezone', $tz,
        '--version', $Book, '--out', "$runDir/$Book/reconcile"
    )
    if (Test-Path -LiteralPath "$inputDir/position_dates.csv") {
        $arguments += @('--position-dates', "$inputDir/position_dates.csv")
    }
    if ($Book -eq 'main') {
        Invoke-PaperPython reconcile_ibkr $arguments
        return
    }
    # The reconciler's CLI only accepts main and shadow. Its offline core accepts the book version.
    @'
from argparse import Namespace
from collections import Counter
from decimal import Decimal
from pathlib import Path
import sys

from scripts.paper import reconcile_ibkr as reconcile

flags, values = sys.argv[1::2], sys.argv[2::2]
options = {flag[2:].replace("-", "_"): value for flag, value in zip(flags, values)}
args = Namespace(position_dates=None, fee=Decimal("2"), slippage_bps=Decimal(0), currency="USD")
vars(args).update(options)
deviations, positions, pnl, exposure, orders, _ = reconcile.run(args)
tickets = {row["ticket_id"]: row for row in reconcile.read_csv(args.tickets, reconcile.TICKETS)}
for order in orders:
    if order["scope"] == "strategy" and order["vwap"] is not None:
        ticket = tickets[order["order_ref"]]
        reference = Decimal(ticket["ref_price"])
        sign = 1 if ticket["side"] == "BUY" else -1
        order["benchmark_price"] = reference
        order["adverse_slippage_cost"] = (
            sign * (order["vwap"] - reference) * order["filled_qty"] * Decimal(ticket["multiplier"])
        )
out = Path(args.out)
out.mkdir(parents=True, exist_ok=True)
for filename, columns, rows in (
    ("step_deviations.csv", reconcile.DEVIATIONS, deviations),
    ("daily_position_diff.csv", reconcile.POSITION_DIFF, positions),
    ("daily_pnl_diff.csv", reconcile.PNL_DIFF, pnl),
    ("execution_exposure.csv", reconcile.EXPOSURE, exposure),
    ("order_reconciliation.csv", reconcile.ORDER_SUMMARY, orders),
):
    reconcile.write_csv(out / filename, columns, rows)
counts = Counter((row["category"], row["code"]) for row in deviations)
report = ["# IBKR Paper D1 reconciliation", "",
          f"Period {pnl[0]['date']} through {pnl[-1]['date']}.",
          "Order benchmarks use the original ticket reference close.", "", "## Deviations", ""]
report.extend(f"- {category} / {code} ({count})" for (category, code), count in sorted(counts.items()))
if not counts:
    report.append("No deviations.")
(out / "reconciliation_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
'@ | & $py -B - @arguments
    if ($LASTEXITCODE -ne 0) { throw "D1 reconciliation exited with code $LASTEXITCODE" }
}

Push-Location (Join-Path $PSScriptRoot '../..')
try {
    $runDir = "data/paper/runs/$RunDate"
    if ($ReconcileOnly) {
        if (!$IbkrDir) { throw '-ReconcileOnly requires -IbkrDir' }
        Invoke-BookReconciliation $ReconcileOnly
        return
    }
    $bars = & $py -B scripts/paper/ingest_topup.py --current-bars
    if ($LASTEXITCODE -ne 0) { throw 'Unable to resolve the published dated-bars file' }
    $mainPositions = "$runDir/main/positions_input.csv"
    if (!(Test-Path -LiteralPath $mainPositions)) { $mainPositions = "$runDir/positions_input.csv" }
    $diagPositions = "$runDir/diag_d1/positions_input.csv"
    $diagPending = "$runDir/diag_d1/pending_orders.csv"
    foreach ($path in @($mainPositions, $diagPositions)) {
        if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing book positions snapshot $path" }
    }

    $previousMain = Get-ChildItem data/paper/runs -Directory |
        Where-Object { $_.Name -match '^\d{4}-\d{2}-\d{2}$' -and $_.Name -lt $RunDate } |
        Sort-Object Name -Descending |
        ForEach-Object { Join-Path $_.FullName 'main/signal_log.csv' } |
        Where-Object { Test-Path -LiteralPath $_ } |
        Select-Object -First 1
    $summary = @("# Daily paper run $RunDate", '')
    $failures = @()
    foreach ($book in @('main', 'shadow', 'diag_d1')) {
        $bookDir = "$runDir/$book"
        $arguments = @('--dated-bars', $bars, '--config', "src/config/paper/$book.json",
                       '--pair', 'CBCSC', '--as-of', $RunDate, '--out-dir', $bookDir) + $incremental
        $previous = Get-ChildItem data/paper/runs -Directory |
            Where-Object { $_.Name -match '^\d{4}-\d{2}-\d{2}$' -and $_.Name -lt $RunDate } |
            Sort-Object Name -Descending |
            Where-Object { (Test-Path -LiteralPath "$($_.FullName)/run_summary.md") -and
                           (Test-Path -LiteralPath "$($_.FullName)/$book/signal_log.csv") } |
            Select-Object -First 1
        if ($previous) {
            $arguments += @('--since', $previous.Name)
            if ($book -ne 'shadow') {
                $arguments += @('--previous-book-signal', (Join-Path $previous.FullName "$book/signal_log.csv"))
            }
            $cursorPath = Join-Path $previous.FullName "$book/paired_bar_cursor.txt"
            $cursor = if (Test-Path -LiteralPath $cursorPath) {
                (Get-Content -Raw -LiteralPath $cursorPath).Trim()
            } else {
                (Import-Csv (Join-Path $previous.FullName "$book/signal_log.csv")).bar_date
            }
            if ($cursor) { $arguments += @('--since-bar', $cursor) }
        }
        if ($book -eq 'main') {
            $arguments += @('--positions', $mainPositions, '--diagnostic-positions', $diagPositions)
            if (Test-Path -LiteralPath $diagPending) { $arguments += @('--diagnostic-pending-orders', $diagPending) }
            if ($previousMain) { $arguments += @('--previous-main-signal', $previousMain) }
        } elseif ($book -eq 'diag_d1') {
            $arguments += @('--positions', $diagPositions, '--main-signal', "$runDir/main/signal_log.csv")
        }
        if ($book -ne 'shadow' -and (Test-Path -LiteralPath "$bookDir/pending_orders.csv")) {
            $arguments += @('--pending-orders', "$bookDir/pending_orders.csv")
        }
        Invoke-PaperPython daily_signal $arguments

        $signal = Import-Csv "$bookDir/signal_log.csv"
        $tickets = @(Import-Csv "$bookDir/order_ticket.csv")
        $positions = "$($signal.contract_a) $($signal.current_qty_a), $($signal.contract_b) $($signal.current_qty_b)"
        if ($book -ne 'shadow') {
            $snapshot = if ($book -eq 'main') { $mainPositions } else { $diagPositions }
            $held = @(Import-Csv $snapshot | Where-Object { [decimal]$_.qty -ne 0 } |
                ForEach-Object { "$($_.local_symbol) $($_.qty)" })
            $positions = if ($held.Count) { $held -join ', ' } else { 'flat' }
        }
        $block = if ($signal.block_reason) { $signal.block_reason } else { 'none' }
        $status = 'skipped (no IBKR input)'
        if ($book -eq 'shadow') {
            $status = 'hypothetical book'
        } elseif ($IbkrDir) {
            try {
                Invoke-BookReconciliation $book
                $deviations = @(Import-Csv "$bookDir/reconcile/step_deviations.csv").Count
                $status = "$deviations deviations. [Report]($book/reconcile/reconciliation_report.md)"
            } catch {
                $failures += "$book reconciliation failed: $_"
                $status = "failed. $_"
            }
        }
        $summary += @("## $book", '',
            "- z $($signal.z) from $($signal.bar_date)",
            "- Action $($signal.action), block reason $block",
            "- Positions $positions",
            "- Target lots $($signal.target_qty_a), $($signal.target_qty_b)",
            "- Tickets $($tickets.Count)")
        foreach ($ticket in $tickets) {
            $summary += "  - $($ticket.ticket_id) $($ticket.side) $($ticket.qty) $($ticket.local_symbol) $($ticket.order_type) at reference $($ticket.ref_price)"
        }
        if ($signal.shadow_entry_bar_date) {
            $summary += "- Shadow entry signal $($signal.shadow_entry_bar_date), run $($signal.shadow_entry_run_date), model fill $($signal.shadow_entry_fill_date), z $($signal.shadow_entry_z), evaluation eligible $($signal.shadow_evaluation_eligible)"
        }
        $summary += @("- Reconciliation $status", '')
        if (Test-Path -LiteralPath "$bookDir/catchup_signal_log.csv") {
            foreach ($missed in (Import-Csv "$bookDir/catchup_signal_log.csv")) {
                $summary += "- Catch-up $($missed.bar_date) action $($missed.action), reason $($missed.block_reason)"
            }
        }
    }
    $summary | Set-Content -Encoding utf8 "$runDir/run_summary.md"
    Write-Output "$runDir/run_summary.md"
    if ($failures) { throw ($failures -join [Environment]::NewLine) }
} finally {
    Pop-Location
}
