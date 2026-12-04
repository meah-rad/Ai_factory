# 备份 AI 软件工厂的运行数据：Postgres + 工作区卷 +（可选）内网证书。
#
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\backup.ps1
#   powershell ... -File scripts\backup.ps1 -Keep 30 -SkipWorkspaces
#
# 产物：backups\aifactory-yyyyMMdd-HHmmss\db.dump + workspaces.tar.gz + certs.zip + manifest.json
# 保留：最近 -Keep 份（默认 14），更旧的整目录删除。
# 注意：备份文件含数据库全量数据（含模型 API Key 密文）与工作区代码，不要提交到 git。

param(
    [string]$OutDir = "backups",
    [int]$Keep = 14,
    [switch]$SkipWorkspaces
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not [System.IO.Path]::IsPathRooted($OutDir)) {
    $OutDir = Join-Path $root $OutDir
}

function Invoke-Compose {
    param([string[]]$ComposeArgs)
    & docker compose @ComposeArgs
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose $($ComposeArgs -join ' ') 失败（exit $LASTEXITCODE）"
    }
}

$postgresId = (& docker compose ps -q postgres).Trim()
if (-not $postgresId) {
    throw "postgres 容器未运行，先执行 docker compose up -d"
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$runDir = Join-Path $OutDir "aifactory-$stamp"
New-Item -ItemType Directory -Path $runDir -Force | Out-Null

Write-Host "备份目录：$runDir"

# ---- 1. 数据库（自定义格式，支持 pg_restore 选择性恢复）----
Write-Host "==> 导出 Postgres"
Invoke-Compose @("exec", "-T", "postgres", "sh", "-c", 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/aifactory.dump')
Invoke-Compose @("cp", "postgres:/tmp/aifactory.dump", (Join-Path $runDir "db.dump"))
Invoke-Compose @("exec", "-T", "postgres", "rm", "-f", "/tmp/aifactory.dump")

# ---- 2. 工作区卷（Agent 生成物；默认备份，可用 -SkipWorkspaces 跳过）----
$workspaceFile = $null
if (-not $SkipWorkspaces) {
    Write-Host "==> 打包工作区卷（aif-workspaces）"
    Invoke-Compose @("exec", "-T", "backend", "sh", "-c", "tar czf /tmp/workspaces.tar.gz -C /workspaces .")
    $workspaceFile = Join-Path $runDir "workspaces.tar.gz"
    Invoke-Compose @("cp", "backend:/tmp/workspaces.tar.gz", $workspaceFile)
    Invoke-Compose @("exec", "-T", "backend", "rm", "-f", "/tmp/workspaces.tar.gz")
}

# ---- 3. 内网证书（ADR-026；丢失后所有客户端要重新信任 CA）----
$certFile = $null
$certsDir = Join-Path $root "deploy/certs"
if (Test-Path $certsDir) {
    Write-Host "==> 打包 deploy/certs"
    $certFile = Join-Path $runDir "certs.zip"
    Compress-Archive -Path (Join-Path $certsDir "*") -DestinationPath $certFile -Force
}

# ---- 4. 清单：时间、commit、文件大小与 SHA256，恢复前先核对 ----
$manifest = [ordered]@{
    created_at = (Get-Date).ToString("o")
    host       = $env:COMPUTERNAME
    git_commit = (& git rev-parse --short HEAD 2>$null | Out-String).Trim()
    git_dirty  = (& git status --porcelain 2>$null | Measure-Object).Count
    files      = @()
}
foreach ($name in @("db.dump", "workspaces.tar.gz", "certs.zip")) {
    $path = Join-Path $runDir $name
    if (Test-Path $path) {
        $manifest.files += [ordered]@{
            name   = $name
            bytes  = (Get-Item $path).Length
            sha256 = (Get-FileHash -Algorithm SHA256 $path).Hash
        }
    }
}
$manifest | ConvertTo-Json -Depth 4 | Set-Content -Path (Join-Path $runDir "manifest.json") -Encoding UTF8

# ---- 5. 保留窗口 ----
$runs = Get-ChildItem $OutDir -Directory -Filter "aifactory-*" | Sort-Object Name -Descending
if ($runs.Count -gt $Keep) {
    $runs | Select-Object -Skip $Keep | ForEach-Object {
        Write-Host "==> 删除旧备份 $($_.Name)"
        Remove-Item $_.FullName -Recurse -Force
    }
}

$sizeMb = [math]::Round(((Get-ChildItem $runDir -File | Measure-Object Length -Sum).Sum / 1MB), 2)
Write-Host "备份完成：$runDir（$sizeMb MB，保留最近 $Keep 份）"
Write-Host "恢复：pg_restore -U <user> -d <db> --clean --if-exists db.dump（先停 backend）"
