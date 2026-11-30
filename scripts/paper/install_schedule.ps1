[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$config = Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot '../../src/config/paper/automation.json') | ConvertFrom-Json
$repo = [IO.Path]::GetFullPath($config.repo)
$runner = Join-Path $repo 'scripts/paper/daily_auto.ps1'
$ps51 = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
if ([TimeZoneInfo]::Local.Id -ne $config.timezone) {
    throw "Set Windows local time zone to $($config.timezone) before registering the weekly local-time triggers."
}
foreach ($path in @($runner, $config.python)) {
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing $path" }
}
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -WakeToRun -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)
$times = [ordered]@{
    premarket = $config.schedule.premarket
    preclose = $config.schedule.preclose_start
    postclose = $config.schedule.postclose
}
Write-Output $config.hours_note
$today = [datetime]::Today.ToString('yyyy-MM-dd')
$firstDay = if ($today -gt $config.start_date) { $today } else { $config.start_date }
foreach ($phase in $times.Keys) {
    $at = [datetime]::ParseExact("$firstDay $($times[$phase])", 'yyyy-MM-dd HH:mm',
                                [Globalization.CultureInfo]::InvariantCulture)
    $trigger = New-ScheduledTaskTrigger -Weekly -WeeksInterval 1 -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At $at
    $args = "-NoProfile -NonInteractive -File ""$runner"" -Phase $phase"
    $action = New-ScheduledTaskAction -Execute $ps51 -Argument $args -WorkingDirectory $repo
    $task = @{
        TaskName = "P010 CB-CSC Paper $phase"; Trigger = $trigger; Action = $action
        Principal = $principal; Settings = $settings; Force = $true
        Description = "Amendment 2 paper automation. $($config.hours_note)"
    }
    Register-ScheduledTask @task
}
