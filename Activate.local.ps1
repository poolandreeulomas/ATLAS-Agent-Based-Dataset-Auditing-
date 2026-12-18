# Activate the .venv for ATLAS development (searches repo root or parent workspace).
# Usage: run this from PowerShell in the repository root: .\Activate.local.ps1

$candidates = @(
    (Join-Path $PSScriptRoot ".venv\Scripts\Activate.ps1"),
    (Join-Path (Resolve-Path "$PSScriptRoot\..") ".venv\Scripts\Activate.ps1")
)

$found = $false
foreach ($venvActivate in $candidates) {
    if (Test-Path $venvActivate) {
        & $venvActivate
        $found = $true
        break
    }
}

if (-not $found) {
    Write-Host "Virtual environment .venv not found in repository root or parent directory." -ForegroundColor Yellow
}
