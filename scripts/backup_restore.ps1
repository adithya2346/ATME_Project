<#
.SYNOPSIS
Non-destructive backup and isolated restore verification for ENERGIX AI staging PostgreSQL.
#>
param(
    [ValidateSet("backup", "verify-restore")]
    [string]$Action = "verify-restore",
    [string]$EnvFile = ".env.staging",
    [string]$ComposeFile = "docker-compose.staging.yml",
    [string]$BackupPath = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not (Test-Path $EnvFile)) {
    throw "Environment file '$EnvFile' not found."
}

$envMap = @{}
foreach ($line in Get-Content $EnvFile) {
    $trimmed = $line.Trim()
    if (-not $trimmed -or $trimmed.StartsWith("#")) { continue }
    $parts = $trimmed -split "=", 2
    if ($parts.Length -eq 2) {
        $envMap[$parts[0].Trim()] = $parts[1].Trim()
    }
}

$pgUser = if ($envMap.ContainsKey("POSTGRES_USER")) { $envMap["POSTGRES_USER"] } else { "energix" }
$pgDb = if ($envMap.ContainsKey("POSTGRES_DB")) { $envMap["POSTGRES_DB"] } else { "energix_staging" }

$backupDir = Join-Path (Get-Location) "runtime/backups"
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

$ts = Get-Date -Format "yyyyMMdd_HHmmss"
if (-not $BackupPath) {
    $BackupPath = Join-Path $backupDir "energix_staging_${ts}.sql"
}

Write-Host "Creating PostgreSQL logical backup at $BackupPath ..."
$dumpContent = & docker compose --env-file $EnvFile -f $ComposeFile exec -T postgres_staging pg_dump -U $pgUser -d $pgDb --no-owner --no-privileges
if ($LASTEXITCODE -ne 0) {
    throw "pg_dump failed."
}
$dumpContent | Out-File -FilePath $BackupPath -Encoding utf8
Write-Host "Backup complete ($((Get-Item $BackupPath).Length) bytes)."

if ($Action -eq "backup") {
    exit 0
}

$verifyDb = "energix_restore_verify_${ts}"
Write-Host "Creating isolated verification database $verifyDb ..."
& docker compose --env-file $EnvFile -f $ComposeFile exec -T postgres_staging psql -U $pgUser -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $verifyDb;" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Failed to create temporary verification DB." }

try {
    Write-Host "Restoring backup into isolated DB $verifyDb ..."
    Get-Content $BackupPath -Raw | & docker compose --env-file $EnvFile -f $ComposeFile exec -T postgres_staging psql -U $pgUser -d $verifyDb -v ON_ERROR_STOP=1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Restore into $verifyDb failed." }

    $verifySql = @"
SELECT
    (SELECT version_num FROM alembic_version LIMIT 1) AS alembic_head,
    (SELECT COUNT(*) FROM organizations) AS orgs,
    (SELECT COUNT(*) FROM buildings) AS buildings,
    (SELECT COUNT(*) FROM energy_readings) AS readings,
    (SELECT COUNT(*) FROM forecast_runs) AS forecast_runs,
    (SELECT COUNT(*) FROM model_registry) AS models;
"@
    $result = $verifySql | & docker compose --env-file $EnvFile -f $ComposeFile exec -T postgres_staging psql -U $pgUser -d $verifyDb -v ON_ERROR_STOP=1 -t -A -F "|"
    if ($LASTEXITCODE -ne 0) { throw "Post-restore verification query failed." }
    Write-Host "RESTORE_VERIFY_OK: $($result.Trim())"
} finally {
    Write-Host "Dropping temporary isolated DB $verifyDb ..."
    & docker compose --env-file $EnvFile -f $ComposeFile exec -T postgres_staging psql -U $pgUser -d postgres -c "DROP DATABASE IF EXISTS $verifyDb;" | Out-Null
}
