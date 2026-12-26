# Puts this PC's Forge on a public https address through Cloudflare, or takes it down again.
# The address changes whenever the tunnel restarts. Run this again to see the current one.
#   powershell -ExecutionPolicy Bypass -File scripts\share.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\share.ps1 -Stop
param([switch]$Stop)

$root = Split-Path $PSScriptRoot
$compose = "compose", "--env-file", "$root\.env", "-f", "$root\infrastructure\docker-compose.yml", "--profile", "share"

if ($Stop) {
    docker @compose rm --stop --force share
    exit $LASTEXITCODE
}

docker @compose up -d --no-build share
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
foreach ($try in 1..30) {
    $url = docker @compose logs --no-log-prefix share |
        Select-String -Pattern "https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com" | Select-Object -Last 1
    if ($url) {
        Write-Host "Forge is public at $($url.Matches[0].Value)" -ForegroundColor Green
        exit 0
    }
    Start-Sleep -Seconds 2
}
Write-Host "No address yet. See: docker logs forge-ai-share-1" -ForegroundColor Yellow
exit 1
