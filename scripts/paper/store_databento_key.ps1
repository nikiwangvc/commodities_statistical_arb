[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$config = Get-Content -Raw "$root/src/config/paper/automation.json" | ConvertFrom-Json
$dir = Join-Path $env:APPDATA 'p010'
$path = Join-Path $dir 'databento.dpapi'
Push-Location -LiteralPath $root
try {
    & $config.python -B -c 'from scripts.paper.databento_key_store import windows_vault; import sys; sys.exit(0 if windows_vault() else 3)'
    if ($LASTEXITCODE -eq 0) {
        & $config.python -B -c 'from scripts.paper.databento_key_store import store_in_vault; store_in_vault()'
        if ($LASTEXITCODE) { throw 'Windows Credential Manager write failed' }
        if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path }
    } elseif ($LASTEXITCODE -eq 3) {
        $secret = Read-Host 'Databento API key' -AsSecureString
        try {
            if ($secret.Length -eq 0) { throw 'No key entered' }
            New-Item -ItemType Directory -Force -Path $dir | Out-Null
            ConvertFrom-SecureString $secret | Set-Content -Encoding ascii -LiteralPath "$path.tmp"
            Move-Item -Force -LiteralPath "$path.tmp" -Destination $path
        } finally {
            $secret.Dispose()
        }
    } else {
        throw 'Could not check the statarb Windows credential backend'
    }
    Write-Output 'Databento key stored for this Windows user.'
} finally {
    Pop-Location
}
