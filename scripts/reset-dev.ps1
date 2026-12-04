# 清理开发库的测试数据。两种模式，默认只做安全的「清测试账号」。
#
#   -PruneTestData  删除 @example.com 测试账号，以及它们创建后已无成员的团队；
#                   保留真实账号（demo@aifarch.local、xinplus@ai.com 等）。
#   -Full           TRUNCATE 所有用户与团队（团队级数据随外键级联清空），
#                   保留 m01_locales 等系统字典。不可撤销。
#
# 用法：
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\reset-dev.ps1 -PruneTestData -Yes
#   powershell ... -File scripts\reset-dev.ps1 -Full            # 交互确认，输入 RESET
#
# 建议先跑 scripts\backup.ps1。清理后测试账号需要重新注册（自检脚本会自动注册）。

param(
    [switch]$PruneTestData,
    [switch]$Full,
    [switch]$Yes
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if ($PruneTestData -eq $Full) {
    throw "必须且只能指定一个模式：-PruneTestData 或 -Full"
}

function Invoke-Compose {
    param([string[]]$ComposeArgs)
    & docker compose @ComposeArgs
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose $($ComposeArgs -join ' ') 失败（exit $LASTEXITCODE）"
    }
}

if (-not (& docker compose ps -q postgres).Trim()) {
    throw "postgres 容器未运行，先执行 docker compose up -d"
}

if ($Full) {
    Write-Host "!! -Full 会清空所有用户、团队与团队级数据（locales 保留）。" -ForegroundColor Yellow
    if (-not $Yes) {
        $answer = Read-Host "确认请输入 RESET"
        if ($answer -ne "RESET") { throw "已取消" }
    }

    $sql = @'
TRUNCATE TABLE m01_teams, m01_users CASCADE;
'@
} else {
    Write-Host "==> 预演：将被删除的测试账号"
    Invoke-Compose @("exec", "-T", "postgres", "sh", "-c", 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "SELECT count(*) FROM m01_users WHERE lower(email) LIKE ''%@example.com''"')

    if (-not $Yes) {
        $answer = Read-Host "删除 @example.com 账号及其遗留团队？输入 yes 确认"
        if ($answer -ne "yes") { throw "已取消" }
    }

    # 顺序很重要：task_nodes.agent_id 是 RESTRICT，先清掉指向待删 Agent 的节点，
    # 再删用户（team_members / tokens 级联），然后删这些用户创建的团队；
    # 最后只清「created_by 已被置空且无任何成员」的孤儿团队，绝不碰真实团队。
    $sql = @'
BEGIN;
CREATE TEMP TABLE doomed_users ON COMMIT DROP AS
    SELECT id FROM m01_users WHERE lower(email) LIKE '%@example.com';
CREATE TEMP TABLE doomed_teams ON COMMIT DROP AS
    SELECT id FROM m01_teams WHERE created_by IN (SELECT id FROM doomed_users);
DELETE FROM m03_task_nodes n
 USING m03_task_graphs g
 WHERE n.graph_id = g.id AND g.team_id IN (SELECT id FROM doomed_teams);
UPDATE m03_task_nodes SET agent_id = NULL
 WHERE agent_id IN (SELECT id FROM m03_agents WHERE team_id IN (SELECT id FROM doomed_teams));
DELETE FROM m01_users WHERE id IN (SELECT id FROM doomed_users);
DELETE FROM m01_teams WHERE id IN (SELECT id FROM doomed_teams);
DELETE FROM m01_teams t
 WHERE t.created_by IS NULL
   AND NOT EXISTS (SELECT 1 FROM m01_team_members m WHERE m.team_id = t.id);
COMMIT;
'@
}

$sqlFile = Join-Path $env:TEMP "aifactory-reset-$PID.sql"
[System.IO.File]::WriteAllText($sqlFile, $sql, (New-Object System.Text.UTF8Encoding($false)))

try {
    Write-Host "==> 执行清理"
    Invoke-Compose @("cp", $sqlFile, "postgres:/tmp/aifactory-reset.sql")
    Invoke-Compose @("exec", "-T", "postgres", "sh", "-c", 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /tmp/aifactory-reset.sql')
    Invoke-Compose @("exec", "-T", "postgres", "rm", "-f", "/tmp/aifactory-reset.sql")
} finally {
    Remove-Item $sqlFile -Force -ErrorAction SilentlyContinue
}

Write-Host "==> 清理后统计"
$stats = "SELECT 'users='||count(*) FROM m01_users UNION ALL SELECT 'teams='||count(*) FROM m01_teams UNION ALL SELECT 'projects='||count(*) FROM m02_projects UNION ALL SELECT 'agents='||count(*) FROM m03_agents UNION ALL SELECT 'skills='||count(*) FROM m05_skills;"
$statsFile = Join-Path $env:TEMP "aifactory-stats-$PID.sql"
[System.IO.File]::WriteAllText($statsFile, $stats, (New-Object System.Text.UTF8Encoding($false)))
try {
    Invoke-Compose @("cp", $statsFile, "postgres:/tmp/aifactory-stats.sql")
    Invoke-Compose @("exec", "-T", "postgres", "sh", "-c", 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -f /tmp/aifactory-stats.sql')
    Invoke-Compose @("exec", "-T", "postgres", "rm", "-f", "/tmp/aifactory-stats.sql")
} finally {
    Remove-Item $statsFile -Force -ErrorAction SilentlyContinue
}

Write-Host "完成。需要测试账号时重新跑 scripts\check.ps1（各步骤会自动注册）。"
