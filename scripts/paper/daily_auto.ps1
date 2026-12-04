[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('premarket', 'preclose', 'postclose')]
    [string]$Phase
)

$ErrorActionPreference = 'Stop'
$config = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '../../src/config/paper/automation.json') | ConvertFrom-Json
$repo = [IO.Path]::GetFullPath($config.repo)
$py = $config.python
$ps51 = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
$eastern = [TimeZoneInfo]::FindSystemTimeZoneById($config.timezone)
$day = [TimeZoneInfo]::ConvertTimeFromUtc([datetime]::UtcNow, $eastern).ToString('yyyy-MM-dd')
$run = Join-Path $repo "$($config.runs)/$day"
$stop = Join-Path $repo $config.stop_file
New-Item -ItemType Directory -Force -Path $run | Out-Null
$log = Join-Path $run "$Phase.log"
$ready = Join-Path $run 'premarket.ready'
$paper = Split-Path (Split-Path $run)
$automationLog = Join-Path $paper 'automation_log.csv'

function Write-PhaseLog([string]$Message) {
    Add-Content -Encoding utf8 -LiteralPath $log -Value "$([datetime]::UtcNow.ToString('o')) $Message"
}

function Assert-Running {
    if ($day -lt $config.start_date) { throw 'Amendment 2 has not reached its start date' }
    if (Test-Path -LiteralPath $stop) { throw 'Automation STOP file exists' }
    if ([TimeZoneInfo]::ConvertTimeFromUtc([datetime]::UtcNow, $eastern).ToString('yyyy-MM-dd') -ne $day) {
        throw 'Automation run date changed'
    }
}

function Send-PhaseNotification([string]$Message) {
    try {
        [void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
        [void][Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType = WindowsRuntime]
        [void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        $escaped = [Security.SecurityElement]::Escape($Message)
        $xml.LoadXml("<toast><visual><binding template='ToastGeneric'><text>CB/CSC Paper automation</text><text>$escaped</text></binding></visual></toast>")
        $app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
        $notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app)
        if ($notifier.Setting.ToString() -ne 'Enabled') { throw 'Windows toast notifications are unavailable' }
        $notifier.Show([Windows.UI.Notifications.ToastNotification]::new($xml))
    } catch {
        try {
            & (Join-Path $env:SystemRoot 'System32/msg.exe') $env:USERNAME '/time:30' $Message
            if ($LASTEXITCODE) { throw 'msg.exe could not deliver' }
        } catch {
            Write-PhaseLog "Notification failed. $_"
        }
    }
}

function Invoke-Bounded {
    param([string]$Program, [string[]]$Arguments, [int]$Seconds = 120, [switch]$AllowStopped)
    if (!$AllowStopped) { Assert-Running }
    $stem = Join-Path $run ([guid]::NewGuid().ToString())
    $out = "$stem.out"
    $err = "$stem.err"
    $quoted = $Arguments | ForEach-Object {
        if ($_ -match '["\r\n]') { throw 'Unsupported character in automation argument' }
        '"' + $_ + '"'
    }
    if ($recoveryDeadline -and !$AllowStopped) {
        $remaining = [math]::Floor(($recoveryDeadline - [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()) / 1000)
        if ($remaining -le 0) { throw 'Premarket recovery reached the placement window' }
        $Seconds = [int][math]::Min($Seconds, $remaining)
    }
    Write-PhaseLog ("Starting " + ($Arguments -join ' '))
    $proc = $null
    try {
        $process = @{
            FilePath = $Program; ArgumentList = $quoted; WorkingDirectory = $repo
            WindowStyle = 'Hidden'; RedirectStandardOutput = $out; RedirectStandardError = $err; PassThru = $true
        }
        $proc = Start-Process @process
        # Retain the process handle or PowerShell 5.1 can lose its exit code.
        $null = $proc.Handle
        if (!$proc.WaitForExit($Seconds * 1000)) {
            & (Join-Path $env:SystemRoot 'System32/taskkill.exe') /PID $proc.Id /T /F | Out-Null
            Write-PhaseLog "Step exit code 124 (timed out after $Seconds seconds)"
            throw "Timed out after $Seconds seconds"
        }
        Write-PhaseLog "Step exit code $($proc.ExitCode)"
        $stdout = @(Get-Content -LiteralPath $out)
        $stderr = @(Get-Content -LiteralPath $err)
        foreach ($line in $stdout) { Write-PhaseLog $line }
        foreach ($line in $stderr) { Write-PhaseLog $line }
        [pscustomobject]@{ Code = $proc.ExitCode; Output = $stdout; ErrorOutput = $stderr }
    } catch {
        if (!$proc) { Write-PhaseLog 'Step exit code 1 (process did not start)' }
        throw
    } finally {
        if ($proc) { $proc.Dispose() }
        foreach ($file in @($out, $err)) {
            if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
        }
    }
}

function Invoke-Python {
    param([string]$Script, [string[]]$Arguments = @(), [int]$Seconds = 120)
    Invoke-Bounded -Program $py -Arguments (@('-B', "$repo/scripts/paper/$Script.py") + $Arguments) -Seconds $Seconds
}

function Require-Success($Result, [string]$Step) {
    if ($Result.Code -ne 0) {
        $reason = $Result.ErrorOutput | Where-Object { $_ -like '*another IBKR session is using market data*' } |
            Select-Object -First 1
        if ($reason) { throw $reason }
        throw "$Step failed with exit code $($Result.Code)"
    }
}

function Invoke-Premarket {
    if (Test-Path -LiteralPath $ready) { Remove-Item -LiteralPath $ready }
    $seam = Invoke-Python ingest_topup @('--last-date')
    Require-Success $seam 'Resolve top-up seam'
    $start = $seam.Output[-1].Trim()
    $end = [datetime]::ParseExact($day, 'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture)
    $published = $false
    for ($attempt = 0; $attempt -lt 2; $attempt++) {
        $endDay = $end.ToString('yyyy-MM-dd')
        if ($endDay -le $start) {
            Write-PhaseLog 'Earlier end reaches the active seam. Using the active bars.'
            $published = $true
            break
        }
        $scope = @('--start', $start, '--end', $endDay)
        $quote = Invoke-Python databento_topup (@('--quote', '--key-from-store') + $scope) 420
        if ($quote.Code -eq 22) {
            Write-PhaseLog "Data unavailable for exclusive end $endDay. Trying one day earlier."
            $end = $end.AddDays(-1)
            continue
        }
        Require-Success $quote 'Top-up quote'
        $download = Invoke-Python databento_topup (@('--execute', '--key-from-store') + $scope) 520
        if ($download.Code -eq 22) {
            Write-PhaseLog "Download preflight was unavailable for $endDay. Trying one day earlier."
            $end = $end.AddDays(-1)
            continue
        }
        Require-Success $download 'Top-up download'
        $closed = @()
        foreach ($date in $config.closed_dates) { $closed += @('--closed-date', $date) }
        $ingest = Invoke-Python ingest_topup ($scope + $closed + @('--automation')) 600
        if ($ingest.Code -eq 22) {
            Write-PhaseLog "Eligible daily data unavailable for exclusive end $endDay. Trying one day earlier."
            $end = $end.AddDays(-1)
            continue
        }
        Require-Success $ingest 'Top-up ingest'
        $published = $true
        break
    }
    if (!$published) { throw 'Incremental data unavailable after the earlier-end retry' }
    Require-Success (Invoke-Python paper_auto_report @('snapshots')) 'Prepare position snapshots'
    $signal = Invoke-Bounded -Program $ps51 -Arguments @(
        '-NoProfile', '-NonInteractive', '-File', "$repo/scripts/paper/run_daily.ps1", '-RunDate', $day
    ) -Seconds 600
    Require-Success $signal 'Build daily signals'
    if ($recoveryDeadline -and [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() -ge $recoveryDeadline) {
        throw 'Premarket recovery reached the placement window'
    }
    Set-Content -Encoding ascii -LiteralPath $ready -Value $day
}

$phaseLock = $null
$recoveryDeadline = $null
$fault = $null
try {
    Write-PhaseLog "Phase $Phase started for $day ET (PID $PID)"
    $phaseLock = [IO.File]::Open((Join-Path $paper 'automation_phase.lock'),
                               [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    Assert-Running
    $broker = @('--auto', '--run-dir', $run, '--port', "$($config.port)", '--client-id', "$($config.client_id)")
    switch ($Phase) {
        'premarket' {
            Invoke-Premarket
        }
        'preclose' {
            if (!(Test-Path -LiteralPath $ready) -or (Get-Content -Raw -LiteralPath $ready).Trim() -ne $day) {
                Write-PhaseLog 'Premarket incomplete. Checking the recovery window.'
                $window = Invoke-Python ib_paper_trader (@('recovery-window') + $broker) 75
                Require-Success $window 'Check premarket recovery window'
                $recoveryDeadline = [long]$window.Output[-1]
                if ($recoveryDeadline -le [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()) {
                    throw 'Premarket recovery has no future placement-window deadline'
                }
                Write-PhaseLog "Premarket recovery started. Window opens at $([DateTimeOffset]::FromUnixTimeMilliseconds($recoveryDeadline))"
                Invoke-Premarket
                $recoveryDeadline = $null
                Write-PhaseLog 'Premarket recovery completed'
            }
            Require-Success (Invoke-Python ib_paper_trader (@('export') + $broker)) 'Pre-close export'
            $preclose = Join-Path $run 'ibkr_preclose'
            if (!(Test-Path -LiteralPath $preclose)) {
                Move-Item -LiteralPath (Join-Path $run 'ibkr') -Destination $preclose
            }
            $placement = Invoke-Python ib_paper_trader (@('place', '--scheduled') + $broker) ([int]$config.session_wait_seconds + 300)
            Require-Success $placement 'Spread placement'
        }
        'postclose' {
            Require-Success (Invoke-Python ib_paper_trader (@('export', '--closing') + $broker)) 'Closing export'
            Require-Success (Invoke-Python paper_auto_report @('report')) 'Closing reconciliation'
        }
    }
    Write-PhaseLog "Phase $Phase completed"
} catch {
    $fault = $_.Exception.Message
    Write-PhaseLog "ERROR $fault"
    if ($phaseLock -and $Phase -ne 'premarket') {
        try {
            $null = Invoke-Bounded -Program $py -Arguments @('-B', "$repo/scripts/paper/paper_auto_report.py",
                'report', '--phase-error', 'See the phase log for the stopping error.') -Seconds 90 -AllowStopped
        } catch {
            Write-PhaseLog "Summary generation failed. $_"
        }
    }
    Send-PhaseNotification "$day $Phase stopped. $fault. See $log"
} finally {
    if ($phaseLock) { $phaseLock.Dispose() }
    $exitCode = if ($fault) { 1 } else { 0 }
    Write-PhaseLog "Phase $Phase exit code $exitCode"
    $status = if ($fault) { 'error' } else { 'ok' }
    [pscustomobject]@{ time_utc = [datetime]::UtcNow.ToString('o'); run_date = $day; phase = $Phase
                       status = $status; message = $fault } |
        Export-Csv -NoTypeInformation -Append -Encoding utf8 -LiteralPath $automationLog
}
exit $exitCode
