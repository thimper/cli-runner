# cli-runner install script for Windows.
#
# Usage (PowerShell, run as current user):
#   .\scripts\install.ps1                # install + register auto-start task
#   .\scripts\install.ps1 -NoService     # install only, skip task registration
#   .\scripts\install.ps1 -Host 0.0.0.0 -Port 8080
#
# What it does:
#   1. Creates a Python venv (if not present) and installs dependencies
#   2. Registers a Windows Task Scheduler task that starts on user logon

param(
    [switch]$NoService,
    [string]$Host = "127.0.0.1",
    [int]$Port = 3456,
    [switch]$Help
)

$ErrorActionPreference = "Stop"

$ServiceName = "cli-runner"
$TaskName    = "cli-runner-server"
$ProjectDir  = (Resolve-Path "$PSScriptRoot\..").Path
$VenvDir     = Join-Path $ProjectDir ".venv"

if ($Help) {
    Write-Host "Usage: .\scripts\install.ps1 [-NoService] [-Host HOST] [-Port PORT]"
    exit 0
}

function Info($msg)  { Write-Host "[INFO]  $msg" }
function OK($msg)    { Write-Host "[OK]    $msg" -ForegroundColor Green }
function Err($msg)   { Write-Host "[ERROR] $msg" -ForegroundColor Red; exit 1 }

# ─── 1. Check Python ─────────────────────────────────────────────────
$Python = $null
foreach ($candidate in @("python3", "python")) {
    $found = Get-Command $candidate -ErrorAction SilentlyContinue
    if ($found) { $Python = $found.Source; break }
}
if (-not $Python) { Err "Python 3.10+ is required but not found in PATH." }

$pyVersion = & $Python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
$pyMajor   = [int](& $Python -c "import sys; print(sys.version_info.major)")
$pyMinor   = [int](& $Python -c "import sys; print(sys.version_info.minor)")

if ($pyMajor -lt 3 -or ($pyMajor -eq 3 -and $pyMinor -lt 10)) {
    Err "Python >= 3.10 required, found $pyVersion"
}
Info "Using Python $pyVersion ($Python)"

# ─── 2. Create venv & install ────────────────────────────────────────
if (-not (Test-Path $VenvDir)) {
    Info "Creating virtual environment at $VenvDir ..."
    & $Python -m venv $VenvDir
}

$Pip    = Join-Path $VenvDir "Scripts\pip.exe"
$PyVenv = Join-Path $VenvDir "Scripts\python.exe"

Info "Installing cli-runner with server dependencies ..."
& $Pip install --quiet --upgrade pip
& $Pip install --quiet -e "$ProjectDir[server]"
OK "Dependencies installed."

# Verify the server module can be imported
& $PyVenv -c "from cli_runner.server.app import create_app"
if ($LASTEXITCODE -ne 0) { Err "Failed to import cli_runner.server -- check installation." }
OK "Server module verified."

if ($NoService) {
    OK "Installation complete (service registration skipped)."
    Write-Host ""
    Write-Host "To start manually:"
    Write-Host "  $PyVenv -m cli_runner.server --host $Host --port $Port"
    exit 0
}

# ─── 3. Register as auto-start scheduled task ────────────────────────
Info "Registering Windows Task Scheduler task: $TaskName"

# Remove existing task if present
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    Info "Removing existing task '$TaskName' ..."
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
}

$Action = New-ScheduledTaskAction `
    -Execute $PyVenv `
    -Argument "-m cli_runner.server --host $Host --port $Port" `
    -WorkingDirectory $ProjectDir

$Trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Seconds 30) `
    -ExecutionTimeLimit (New-TimeSpan -Days 0)  # no time limit

$Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Description "cli-runner API server (OpenAI-compatible, backed by local CLI AI tools)" `
    | Out-Null

# Start the task now
Start-ScheduledTask -TaskName $TaskName

OK "Scheduled task '$TaskName' registered and started."
Write-Host ""
Write-Host "Useful commands:"
Write-Host "  Get-ScheduledTask -TaskName $TaskName          # status"
Write-Host "  Start-ScheduledTask -TaskName $TaskName        # start"
Write-Host "  Stop-ScheduledTask -TaskName $TaskName         # stop"
Write-Host "  Unregister-ScheduledTask -TaskName $TaskName   # remove"
Write-Host ""
OK "cli-runner is running at http://${Host}:${Port}"
Write-Host "  Health check:  curl http://${Host}:${Port}/health"
Write-Host "  Models:        curl http://${Host}:${Port}/v1/models"
