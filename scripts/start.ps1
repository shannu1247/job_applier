# Start Job Applier on this laptop: the app (Docker) and the browser helper, then open it.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File scripts\start.ps1
# Add -Build after you change the code (rebuilds the containers).
# -NoOpen skips opening the browser (used when it runs at Windows sign-in).
param([switch]$Build, [switch]$NoOpen)

# Docker writes progress and warnings to stderr; exit codes are checked instead.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# 1. Docker Desktop must be running.
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Starting Docker Desktop..."
    Start-Process "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe"
    for ($i = 0; $i -lt 60; $i++) {
        Start-Sleep -Seconds 3
        docker info *> $null
        if ($LASTEXITCODE -eq 0) { break }
    }
    if ($LASTEXITCODE -ne 0) { throw "Docker Desktop did not start. Open it yourself and run this again." }
}

# 2. The app: database, Redis, API, worker and web page.
Write-Host "Starting the app..."
if ($Build) { docker compose up -d --build } else { docker compose up -d }
if ($LASTEXITCODE -ne 0) { throw "docker compose failed (see above)." }

$ready = $false
for ($i = 0; $i -lt 40; $i++) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://localhost:8080/api/v1/health"
        if ($r.StatusCode -eq 200) { $ready = $true; break }
    } catch { }
    Start-Sleep -Seconds 3
}
if (-not $ready) { throw "The app did not answer at http://localhost:8080. Run: docker compose logs api web" }

# 3. The browser helper (for filling application forms), in its own window.
$helperUp = $false
try {
    $h = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:8765/health"
    $helperUp = $h.StatusCode -eq 200
} catch { }
if ($helperUp) {
    Write-Host "Browser helper already running."
} else {
    Write-Host "Starting the browser helper in a new window (keep it open)..."
    $cmd = "`$env:PLAYWRIGHT_BROWSERS_PATH='0'; Set-Location '$Root'; .\.venv\Scripts\python.exe -m browser_worker"
    Start-Process powershell -ArgumentList "-NoExit", "-Command", $cmd -WindowStyle Minimized
}

Write-Host "Job Applier is running: http://localhost:8080"
if (-not $NoOpen) { Start-Process "http://localhost:8080" }
