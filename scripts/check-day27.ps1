#requires -Version 5.1
<#
    Day 27 自检：中断恢复 + 容器自动重启 + 汇总补算 + 数据库备份。
    - 直接写入 running 记录，重启后端后应变成 failed 且带 *_INTERRUPTED 错误码
    - 部署容器被 docker stop 后，运行采样器应自动拉起
    - POST /analytics/backfill 返回 rows，备份脚本产出可读 dump
    用法：powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day27.ps1
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d27-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp -Force | Out-Null
$script:failures = New-Object System.Collections.Generic.List[string]

function Req {
    param([string]$Method, [string]$Path, $Body, [hashtable]$Headers)
    $out = Join-Path $tmp 'body.json'
    $cmd = @('-s', '-o', $out, '-w', '%{http_code}', '-X', $Method, "$base$Path")
    if ($null -ne $Body) {
        $reqFile = Join-Path $tmp 'req.json'
        [System.IO.File]::WriteAllText($reqFile, ($Body | ConvertTo-Json -Compress -Depth 8), (New-Object System.Text.UTF8Encoding($false)))
        $cmd += @('-H', 'Content-Type: application/json', '--data-binary', "@$reqFile")
    }
    if ($Headers) { foreach ($k in $Headers.Keys) { $cmd += @('-H', "$k`: $($Headers[$k])") } }
    $code = [int](& curl.exe @cmd)
    $raw = if (Test-Path $out) { [System.IO.File]::ReadAllText($out, [System.Text.Encoding]::UTF8) } else { '' }
    $parsed = $null
    if ($raw) { try { $parsed = $raw | ConvertFrom-Json } catch { $parsed = $raw } }
    return [pscustomobject]@{ code = $code; body = $parsed; raw = $raw }
}

function Sql([string]$query) {
    $out = & docker exec aif-postgres psql -U aif -d aifactory -t -A -q -c $query 2>&1
    if ($LASTEXITCODE -ne 0) { throw "psql failed: $out" }
    return ($out | Out-String).Trim()
}

function Fail($msg) { $script:failures.Add($msg) }
function Expect($label, $actual, $expected, $extra) {
    if ($actual -ne $expected) { Fail "$label：期望 $expected，实际 $actual $extra" }
}
function WaitHealthy([int]$seconds = 120) {
    $deadline = (Get-Date).AddSeconds($seconds)
    while ((Get-Date) -lt $deadline) {
        $status = & docker inspect -f '{{.State.Health.Status}}' aif-backend 2>$null
        if ($status -eq 'healthy') { return $true }
        Start-Sleep -Seconds 3
    }
    return $false
}

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$email = "d27-$suffix@example.com"
$r = Req 'POST' '/auth/register' @{ email = $email; password = 'Check-It-123'; display_name = 'D27 Owner'; locale = 'zh-CN' }
Expect '注册' $r.code 201 ''
$auth = @{ Authorization = "Bearer $($r.body.tokens.access_token)" }
$r = Req 'POST' '/teams' @{ name = "D27 Team $suffix" } $auth
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$auth['X-Team-Id'] = $teamId
$r = Req 'POST' '/projects' @{ name = "D27 Project $suffix" } $auth
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id
$slug = $r.body.slug

# A. 三类运行中记录
$devRunId = Sql "INSERT INTO m03_dev_runs (team_id, project_id, requirement, status, round) VALUES ('$teamId','$projectId','Day27 recovery check requirement', 'running', 0) RETURNING id;"
$devStepId = Sql "INSERT INTO m03_dev_steps (run_id, stage, status) VALUES ('$devRunId','plan','running') RETURNING id;"
$prodRunId = Sql "INSERT INTO m12_production_runs (team_id, project_id, requirement_text, status, stage) VALUES ('$teamId','$projectId','Day27 production recovery', 'running', 'develop') RETURNING id;"
$prodStepId = Sql "INSERT INTO m12_production_steps (run_id, stage, seq, status) VALUES ('$prodRunId','develop',4,'running') RETURNING id;"

$r = Req 'PUT' "/projects/$projectId/deploy-target" @{ kind = 'port' } $auth
Expect '部署目标' $r.code 200 ''
$r = Req 'GET' "/projects/$projectId/deployment-plan" $null $auth
$usedPorts = @($r.body.ports_used)
$port = 14100..16100 | Where-Object { $usedPorts -notcontains $_ } | Select-Object -First 1
if (-not $port) { throw '没有空闲端口' }
$deployId = Sql "INSERT INTO m08_deployments (target_id, project_id, team_id, revision, image_ref, container_name, port, url, log, status) SELECT id, '$projectId', '$teamId', 1, 'aifactory/apps/$slug:v1', 'aif-app-$slug-v1', 8080, '', '', 'pending' FROM m08_deploy_targets WHERE project_id = '$projectId' RETURNING id;"

# B. 汇总补算
$r = Req 'POST' '/analytics/backfill' @{ days = 3 } $auth
Expect '补算接口' $r.code 200 ''
if ($r.body.rows -lt 0) { Fail "补算 rows 非法：$($r.body.rows)" }
if ($r.body.days -ne 3) { Fail "补算 days：$($r.body.days)" }

# C. 数据库备份
& (Join-Path $PSScriptRoot 'backup-db.ps1') -Keep 7 | Out-Host
$dump = Get-ChildItem -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) 'backups') -Filter 'aifactory-*.dump' |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $dump) { Fail '备份未生成' }
elseif ($dump.Length -lt 1024) { Fail "备份过小：$($dump.Length)" }
else { Write-Host "备份 OK：$($dump.Name) ($($dump.Length) bytes)" }

# D. 重启 backend，验证恢复
Write-Host '重启 backend 验证中断恢复 ...'
$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& docker compose -f (Join-Path (Split-Path -Parent $PSScriptRoot) 'docker-compose.yml') restart backend 2>&1 | Out-Null
$restartCode = $LASTEXITCODE
$ErrorActionPreference = $prevEap
if ($restartCode -ne 0) { throw "docker compose restart failed: $restartCode" }
if (-not (WaitHealthy 150)) { throw 'backend 重启后未恢复健康' }

$r = Req 'GET' "/dev-runs/$devRunId" $null $auth
Expect '开发运行恢复状态' $r.body.status 'failed' ''
Expect '开发运行恢复码' $r.body.error_code 'DEV_RUN_INTERRUPTED' ''
$r = Req 'GET' "/production-runs/$prodRunId" $null $auth
Expect '生产运行恢复状态' $r.body.status 'failed' ''
Expect '生产运行恢复码' $r.body.error_code 'PRODUCTION_INTERRUPTED' ''
$r = Req 'GET' "/deployments/$deployId" $null $auth
Expect '部署恢复状态' $r.body.status 'failed' ''
Expect '部署恢复码' $r.body.error_code 'DEPLOY_INTERRUPTED' ''
$stepStatus = Sql "SELECT status || ':' || coalesce(error_code,'') FROM m03_dev_steps WHERE id = '$devStepId';"
Expect '开发步骤恢复' $stepStatus 'failed:DEV_RUN_INTERRUPTED' ''
$prodStepStatus = Sql "SELECT status || ':' || coalesce(error_code,'') FROM m12_production_steps WHERE id = '$prodStepId';"
Expect '生产步骤恢复' $prodStepStatus 'failed:PRODUCTION_INTERRUPTED' ''

# E. 容器被强停后自动拉起
$wt = Req 'POST' "/projects/$projectId/workspace" $null $auth
Expect '建工作区' $wt.code 201 ''
$app = @'
import json
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SID = uuid.uuid4().hex


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"ok": True, "message": "Day27 auto restart"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        return


ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
'@
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'app.py'; content = $app; message = 'add app' } $auth
Expect '写 app.py' $r.code 200 ''
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'requirements.txt'; content = '# stdlib only'; message = 'add req' } $auth
Expect '写 requirements' $r.code 200 ''
$r = Req 'POST' "/projects/$projectId/builds" $null $auth
Expect '构建' $r.code 202 ''
$buildDeadline = (Get-Date).AddMinutes(4)
while ((Get-Date) -lt $buildDeadline) {
    $b = Req 'GET' "/builds/$($r.body.id)" $null $auth
    if ($b.body.status -eq 'succeeded') { break }
    if ($b.body.status -eq 'failed') { throw "构建失败：$($b.body.log)" }
    Start-Sleep -Seconds 3
}
$r = Req 'POST' "/projects/$projectId/deployments" @{ build_id = $b.body.id } $auth
Expect '部署' $r.code 202 ''
if ($r.code -ne 202) { throw "部署请求失败：$($r.raw)" }
$depId = $r.body.id
$cname = "aif-app-$slug-v1"
$depDeadline = (Get-Date).AddMinutes(3)
while ((Get-Date) -lt $depDeadline) {
    $d = Req 'GET' "/deployments/$depId" $null $auth
    if ($d.body.status -eq 'deployed') { break }
    if ($d.body.status -eq 'failed') { throw "部署失败：$($d.body.log)" }
    Start-Sleep -Seconds 3
}
if ($d.body.status -ne 'deployed') { throw "部署超时：$($d.body.status)" }
$cname = $d.body.container_name
if (-not $cname) { $cname = "aif-app-$slug-v$($d.body.revision)" }
Write-Host "部署容器：$cname"
$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& docker stop $cname 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { Fail 'docker stop 失败' }
$restartDeadline = (Get-Date).AddSeconds(120)
$restarted = $false
while ((Get-Date) -lt $restartDeadline) {
    $state = & docker inspect -f '{{.State.Status}}' $cname 2>$null
    if ($state -eq 'running') { $restarted = $true; break }
    Start-Sleep -Seconds 5
}
$ErrorActionPreference = $prevEap
if (-not $restarted) { Fail '容器未被自动拉起' } else { Write-Host '自动拉起 OK' }

# F. 清理
$prevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& docker rm -f $cname 2>&1 | Out-Null
& docker exec aif-traefik rm -f "/etc/traefik/dynamic/$cname.yml" "/etc/traefik/dynamic/$cname.yml.off" 2>&1 | Out-Null
$ErrorActionPreference = $prevEap
Sql "DELETE FROM m02_projects WHERE id = '$projectId';" | Out-Null

if ($script:failures.Count -gt 0) {
    Write-Host ''
    foreach ($f in $script:failures) { Write-Host "FAIL $f" -ForegroundColor Red }
    Write-Host "Day27 自检失败：$($script:failures.Count) 项" -ForegroundColor Red
    exit 1
}
Write-Host ''
Write-Host 'Day27 自检通过' -ForegroundColor Green
