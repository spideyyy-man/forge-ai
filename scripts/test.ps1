# FORGE AI — Cross-Service Test Runner (Windows PowerShell)
# Run from the repository root: .\scripts\test.ps1 [-Build] [-Lint]

param(
    [switch]$Build,
    [switch]$Lint
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Write-Host "=== 1/4 Backend API tests (apps/api) ===" -ForegroundColor Cyan
Push-Location (Join-Path $root "apps/api")
try {
    if (Test-Path ".\venv\Scripts\python.exe") {
        & .\venv\Scripts\python.exe -m pytest -q
    } else {
        python -m pytest -q
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host "`n=== 2/4 Local Agent tests (services/local-agent) ===" -ForegroundColor Cyan
$tempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath()).TrimEnd('\', '/')
$runDirName = "forge-ai-pytest-" + [System.Guid]::NewGuid().ToString("N")
$pytestBaseTemp = Join-Path $tempRoot $runDirName
$createdBaseTemp = $false

Push-Location (Join-Path $root "services/local-agent")
try {
    New-Item -ItemType Directory -Path $pytestBaseTemp -ErrorAction Stop | Out-Null
    $createdBaseTemp = $true

    if (Test-Path ".\venv\Scripts\python.exe") {
        & .\venv\Scripts\python.exe -m pytest -q "--basetemp=$pytestBaseTemp"
    } else {
        python -m pytest -q "--basetemp=$pytestBaseTemp"
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
    if ($createdBaseTemp -and (Test-Path -LiteralPath $pytestBaseTemp)) {
        $resolvedTempRoot = [System.IO.Path]::GetFullPath($tempRoot).TrimEnd('\', '/')
        $resolvedBaseTemp = [System.IO.Path]::GetFullPath($pytestBaseTemp).TrimEnd('\', '/')
        $leafName = Split-Path -Leaf $resolvedBaseTemp
        $expectedPrefix = $resolvedTempRoot + [System.IO.Path]::DirectorySeparatorChar
        if ($resolvedBaseTemp.StartsWith($expectedPrefix, [System.StringComparison]::OrdinalIgnoreCase) -and $leafName -match '^forge-ai-pytest-[0-9a-f]{32}$') {
            Remove-Item -LiteralPath $resolvedBaseTemp -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Host "`n=== 3/4 Skill Intelligence tests (packages/skill-intelligence) ===" -ForegroundColor Cyan
Push-Location (Join-Path $root "packages/skill-intelligence")
try {
    python -m pip install -e .
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    python -m pytest -q
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    Pop-Location
}

Write-Host "`n=== 4/4 Frontend checks (apps/web) ===" -ForegroundColor Cyan
Push-Location (Join-Path $root "apps/web")
try {
    npx tsc --noEmit
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ($Lint) {
        npm run lint
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
    if ($Build) {
        npm run build
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
} finally {
    Pop-Location
}

Write-Host "`nAll selected FORGE AI checks passed." -ForegroundColor Green
