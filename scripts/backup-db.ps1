#Requires -Version 5.1
<#
Backup the PostgreSQL database to a custom-format dump and verify it.

Usage:
  pwsh scripts/backup-db.ps1
  pwsh scripts/backup-db.ps1 -Keep 14

Restore (manual, PowerShell):
  docker cp backups/aifactory-....dump aif-postgres:/tmp/restore.dump
  docker exec aif-postgres pg_restore -U aif -d aifactory --clean --if-exists /tmp/restore.dump
  docker exec aif-postgres rm -f /tmp/restore.dump

The dump stays in the repository's backups/ directory and is never committed.
#>
param(
    [string]$OutputDir = "backups",
    [int]$Keep = 7
)

$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$target = if ([System.IO.Path]::IsPathRooted($OutputDir)) { $OutputDir } else { Join-Path $root $OutputDir }
New-Item -ItemType Directory -Force -Path $target | Out-Null

$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMdd-HHmmss")
$name = "aifactory-$stamp.dump"
$local = Join-Path $target $name
$remote = "/tmp/$name"

Write-Host "Backing up aifactory to $local ..."
docker exec aif-postgres pg_dump -U aif -d aifactory -Fc -f $remote
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }

$listing = docker exec aif-postgres pg_restore -l $remote
if ($LASTEXITCODE -ne 0) { throw "pg_restore -l failed with exit code $LASTEXITCODE" }
if (-not ($listing -match "Archive created at")) { throw "dump header is not a valid pg_dump archive" }

docker cp "aif-postgres:$remote" $local
if ($LASTEXITCODE -ne 0) { throw "docker cp failed with exit code $LASTEXITCODE" }
docker exec aif-postgres rm -f $remote | Out-Null

$size = (Get-Item -LiteralPath $local).Length
if ($size -lt 1024) { throw "backup is too small: $size bytes" }
Write-Host "OK $name ($size bytes)"

$old = Get-ChildItem -LiteralPath $target -Filter "aifactory-*.dump" |
    Sort-Object LastWriteTime -Descending |
    Select-Object -Skip $Keep
foreach ($item in $old) {
    Remove-Item -LiteralPath $item.FullName -Force
    Write-Host "pruned $($item.Name)"
}
