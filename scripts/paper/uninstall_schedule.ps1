[CmdletBinding(SupportsShouldProcess)]
param()

$ErrorActionPreference = 'Stop'
foreach ($phase in @('premarket', 'preclose', 'postclose')) {
    $name = "P010 CB-CSC Paper $phase"
    $task = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
    if ($task -and $PSCmdlet.ShouldProcess($name, 'Stop and unregister scheduled task')) {
        if ($task.State -eq 'Running') { Stop-ScheduledTask -InputObject $task }
        Unregister-ScheduledTask -InputObject $task -Confirm:$false
    }
}
