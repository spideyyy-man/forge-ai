<#
.SYNOPSIS
    Package the FORGE AI Local Workspace Agent into a standalone Windows executable.
.DESCRIPTION
    Installs PyInstaller (and optional pystray/pillow for the tray launcher) inside
    services/local-agent/venv and builds dist/forge-local-agent.exe.
#>
param(
    [switch]$Tray
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$AgentDir = Join-Path $RepoRoot "services\local-agent"
$Python = Join-Path $AgentDir "venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    throw "Local agent virtualenv not found at $Python. Run .\scripts\setup.ps1 first."
}

Push-Location $AgentDir
try {
    Write-Host "Ensuring PyInstaller is installed in local-agent venv..." -ForegroundColor Cyan
    & $Python -m pip install --quiet pyinstaller
    if ($Tray) {
        Write-Host "Installing optional tray dependencies (pystray, pillow)..." -ForegroundColor Cyan
        & $Python -m pip install --quiet pystray pillow
    }

    $Entry = if ($Tray) { "tray.py" } else { "run.py" }
    $ExeName = if ($Tray) { "forge-local-agent-tray" } else { "forge-local-agent" }
    $ExtraArgs = if ($Tray) { @("--windowed") } else { @("--console") }

    Write-Host "Building $ExeName.exe from $Entry..." -ForegroundColor Cyan
    & $Python -m PyInstaller --noconfirm --onefile --name $ExeName @ExtraArgs $Entry

    $OutPath = Join-Path $AgentDir "dist\$ExeName.exe"
    if (Test-Path $OutPath) {
        Write-Host "Built standalone agent executable: $OutPath" -ForegroundColor Green
    } else {
        throw "Build finished without producing $OutPath"
    }
} finally {
    Pop-Location
}
