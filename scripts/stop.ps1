# Stop Job Applier: the browser helper and the containers. Your data stays in Docker volumes.
# Run:  powershell -ExecutionPolicy Bypass -File scripts\stop.ps1
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# The browser helper listens on 127.0.0.1:8765.
$conn = Get-NetTCPConnection -LocalAddress 127.0.0.1 -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
foreach ($c in $conn) {
    Stop-Process -Id $c.OwningProcess -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Browser helper stopped."
}

docker compose stop
Write-Host "Job Applier stopped. Start again with scripts\start.ps1"
