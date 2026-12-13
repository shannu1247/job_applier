# Back up Job Applier: the database and the stored files (resumes, screenshots, Excel).
# Run:  powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
# Writes backups\job-applier-<date-time>\ (db.dump + files.tar.gz) and keeps the newest 14.
# The backups contain your personal data and Gmail connection (encrypted): keep them private.
# To restore, see README "Backups".
param([int]$Keep = 14)

# Docker writes progress and warnings to stderr; exit codes are checked instead.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$stamp = Get-Date -Format "yyyy-MM-dd_HHmm"
$dir = Join-Path $Root "backups\job-applier-$stamp"
New-Item -ItemType Directory -Force $dir | Out-Null

# Database (custom format: restore with pg_restore).
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/db.dump'
if ($LASTEXITCODE -ne 0) { throw "Database backup failed. Is the app running? (scripts\start.ps1)" }
$pg = docker compose ps -q postgres
docker cp "${pg}:/tmp/db.dump" (Join-Path $dir "db.dump")
docker compose exec -T postgres rm -f /tmp/db.dump

# Stored files (the app volume).
docker run --rm -v job-applier_appdata:/data:ro -v "${dir}:/backup" alpine tar czf /backup/files.tar.gz -C /data .
if ($LASTEXITCODE -ne 0) { throw "File backup failed." }

# Keep the newest $Keep backups.
Get-ChildItem (Join-Path $Root "backups") -Directory -Filter "job-applier-*" |
    Sort-Object Name -Descending | Select-Object -Skip $Keep |
    ForEach-Object { Remove-Item -Recurse -Force -Confirm:$false $_.FullName }

$size = (Get-ChildItem $dir | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Backup saved: {0} ({1:N1} MB)" -f $dir, $size)
