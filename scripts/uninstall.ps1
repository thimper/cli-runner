# cli-runner uninstall script for Windows.
#
# Usage:
#   .\scripts\uninstall.ps1            # stop task + remove registration
#   .\scripts\uninstall.ps1 -Purge     # also remove .venv

param(
    [switch]$Purge,
    [switch]$Help
)

$ErrorActionPreference = "Stop"

$TaskName   = "cli-runner-server"
$ProjectDir = (Resolve-Path "$PSScriptRoot\..").Path
$VenvDir    = Join-Path $ProjectDir ".venv"

if ($Help) {
    Write-Host "Usage: .\scripts\uninstall.ps1 [-Purge]"
    exit 0
}

function Info($msg) { Write-Host "[INFO]  $msg" }
function OK($msg)   { Write-Host "[OK]    $msg" -ForegroundColor Green }

# ─── Remove scheduled task ────────────────────────────────────────────
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    Info "Stopping scheduled task '$TaskName' ..."
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Info "Removing scheduled task ..."
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    OK "Scheduled task removed."
} else {
    Info "No scheduled task '$TaskName' found, skipping."
}

# ─── Purge venv ───────────────────────────────────────────────────────
if ($Purge -and (Test-Path $VenvDir)) {
    Info "Removing virtual environment: $VenvDir"
    Remove-Item -Recurse -Force $VenvDir
    OK "Virtual environment removed."
}

OK "cli-runner uninstalled."
