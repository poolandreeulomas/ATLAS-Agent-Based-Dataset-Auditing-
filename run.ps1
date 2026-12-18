# One-command launcher for ATLAS on Windows (PowerShell).
# Usage: .\run.ps1 [--tui | --classic | --batch] [--reset-key] [--reinstall]

$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$launcher = Join-Path $scriptDir "run.py"

$pythonCmd = $null
$pythonArgs = @()

if (Get-Command python -ErrorAction SilentlyContinue) {
    & python -c "import sys; raise SystemExit(0)" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $pythonCmd = "python"
    }
}
if (-not $pythonCmd -and (Get-Command py -ErrorAction SilentlyContinue)) {
    & py -3 -c "import sys; raise SystemExit(0)" 2>$null
    if ($LASTEXITCODE -eq 0) {
        $pythonCmd = "py"
        $pythonArgs = @("-3")
    }
}
if (-not $pythonCmd) {
    Write-Host "Error: Python 3.10+ is required. Download it from https://www.python.org/downloads/" -ForegroundColor Red
    exit 1
}

& $pythonCmd @pythonArgs $launcher @args
exit $LASTEXITCODE
