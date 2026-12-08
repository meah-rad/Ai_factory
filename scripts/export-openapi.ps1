param(
    [string]$Base = 'http://localhost:8000',
    [string]$Out = 'docs/openapi.json'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$target = Join-Path $root $Out
$code = & curl.exe -s -o $target -w '%{http_code}' "$Base/api/v1/openapi.json"
if ([int]$code -ne 200) { Write-Host "export failed: HTTP $code" -ForegroundColor Red; exit 1 }
$size = (Get-Item $target).Length
if ($size -lt 10000) { Write-Host "export too small: $size bytes" -ForegroundColor Red; exit 1 }
Write-Host "openapi exported: $target ($size bytes)"
exit 0
