#requires -Version 5.1
<#
    M09 运行管理 + M11 使用分析自检（Day 17 验收）。

    真实走一遍：建项目 -> 构建镜像 -> 部署容器 -> 通过 Traefik 访问产生日志 ->
    查运行总览（running/无异常）-> 采样并读回 CPU/内存 -> 读容器日志 ->
    重启容器 -> 增量采集 access.log -> 查项目使用量（pv/uv/错误/P95/评分）|
    团队应用对比 -> 非法 range -> 成员权限 -> 跨团队隔离。

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day17.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d17-' + [guid]::NewGuid().ToString('N'))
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
    return [pscustomobject]@{ code = $code; body = $parsed }
}

function Fail($msg) { $script:failures.Add($msg) }
function Expect($label, $actual, $expected, $extra) {
    if ($actual -ne $expected) { Fail "$label：期望 $expected，实际 $actual $extra" }
}
function ErrCode($r) { if ($r.body -and $r.body.error) { [string]$r.body.error.code } else { '' } }

function WaitBuild {
    param([string]$BuildId, [hashtable]$Headers)
    $deadline = (Get-Date).AddMinutes(6)
    $last = $null
    while ((Get-Date) -lt $deadline) {
        $r = Req 'GET' "/builds/$BuildId" $null $Headers
        if ($r.code -ne 200) { Fail "轮询构建 $BuildId 失败：$($r.code)"; return $null }
        $last = $r
        $st = [string]$r.body.status
        if ($st -in @('succeeded', 'failed', 'cancelled')) { return $r }
        Start-Sleep -Milliseconds 1200
    }
    Fail "构建 $BuildId 超时（最后状态 $($last.body.status)）"
    return $last
}

function WaitDeploy {
    param([string]$DeploymentId, [hashtable]$Headers)
    $deadline = (Get-Date).AddMinutes(3)
    $last = $null
    while ((Get-Date) -lt $deadline) {
        $r = Req 'GET' "/deployments/$DeploymentId" $null $Headers
        if ($r.code -ne 200) { Fail "轮询部署 $DeploymentId 失败：$($r.code)"; return $null }
        $last = $r
        $st = [string]$r.body.status
        if ($st -in @('deployed', 'failed', 'stopped')) { return $r }
        Start-Sleep -Milliseconds 1200
    }
    Fail "部署 $DeploymentId 超时（最后状态 $($last.body.status)）"
    return $last
}

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$password = 'Check-It-123'
$authA = @{}
$authB = @{}

$r = Req 'POST' '/auth/register' @{ email = "d17-a-$suffix@example.com"; password = $password; display_name = 'D17 A'; locale = 'zh-CN' }
Expect '注册 A' $r.code 201 ''
$authA.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/auth/register' @{ email = "d17-b-$suffix@example.com"; password = $password; display_name = 'D17 B'; locale = 'en' }
Expect '注册 B' $r.code 201 ''
$authB.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/teams' @{ name = "D17 Team $suffix" } $authA
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$authA['X-Team-Id'] = $teamId

$r = Req 'POST' "/teams/$teamId/members" @{ email = "d17-b-$suffix@example.com"; role = 'member' } $authA
Expect 'B 加入团队' $r.code 201 ''
$authB['X-Team-Id'] = $teamId

$r = Req 'POST' '/projects' @{ name = 'Day17 运行分析'; description = '运行监控与使用分析'; locale = 'zh-CN'; requirement = '一个最小的 Python 服务' } $authA
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id
Write-Host "  project=$($r.body.slug)"

$r = Req 'POST' "/projects/$projectId/workspace" $null $authA
Expect '初始化工作区' $r.code 201 ''

$appCode = @"
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/missing":
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"NOT-FOUND")
            return
        if self.path == "/boom":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"BOOM")
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"RUNTIME-OK")


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
"@
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'app.py'; content = $appCode } $authA
Expect '写 app.py' $r.code 200 ''
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'requirements.txt'; content = '# stdlib only' } $authA
Expect '写 requirements.txt' $r.code 200 ''

# ---- 构建 + 部署 ----
$r = Req 'POST' "/projects/$projectId/builds" $null $authA
Expect '触发构建' $r.code 202 ''
$buildId = $r.body.id
$buildTag = [string]$r.body.tag
$built = WaitBuild $buildId $authA
if (-not $built) { exit 1 }
if ([string]$built.body.status -ne 'succeeded') {
    Fail "构建未成功（$([string]$built.body.status)）"
    exit 1
}

$appHost = "day17-$suffix.apps.localhost"
$r = Req 'PUT' "/projects/$projectId/deploy-target" @{ kind = 'traefik'; app_host = $appHost; image_ref = $buildTag; env = @{}; enabled = $true } $authA
Expect '保存部署目标' $r.code 200 ''
$targetPort = [int]$r.body.port

$r = Req 'POST' "/projects/$projectId/deployments" @{ image_ref = $buildTag } $authA
Expect '触发部署' $r.code 202 ''
$deploymentId = $r.body.id
$deployment = WaitDeploy $deploymentId $authA
if (-not $deployment) { exit 1 }
if ([string]$deployment.body.status -ne 'deployed') {
    Fail "部署未成功（$([string]$deployment.body.status) / $([string]$deployment.body.error_code)）"
    exit 1
}
$containerName = [string]$deployment.body.container_name
Write-Host "  deployed $containerName -> http://localhost:$targetPort"

# ---- 通过 Traefik 访问，产生 access.log（含一次 404） ----
for ($i = 0; $i -lt 3; $i++) {
    $body = (& curl.exe -s --max-time 20 -H "Host: $appHost" 'http://localhost/')
    if ($body -notmatch 'RUNTIME-OK') { Fail "Traefik 返回内容不对：$body" }
}
$null = (& curl.exe -s --max-time 20 -o $null -w '%{http_code}' -H "Host: $appHost" 'http://localhost/missing')
$null = (& curl.exe -s --max-time 20 -o $null -w '%{http_code}' -H "Host: $appHost" 'http://localhost/boom')
Start-Sleep -Seconds 2

# ---- 运行总览 ----
$r = Req 'GET' "/projects/$projectId/runtime" $null $authA
Expect '运行总览' $r.code 200 ''
$item = $null
if ($r.body.items) { $item = @($r.body.items)[0] }
if (-not $item) {
    Fail '运行总览里没有容器'
} else {
    Expect '容器名' ([string]$item.container_name) $containerName ''
    Expect '容器状态' ([string]$item.container_status) 'running' ''
    Expect '部署状态' ([string]$item.deployment_status) 'deployed' ''
    if (@($item.anomalies).Count -ne 0) { Fail "健康容器不应有异常：$(@($item.anomalies) -join ',')" }
    Write-Host "  runtime: $($item.container_name) cpu=$($item.cpu_pct)% mem=$($item.mem_mb)MB"
}

# ---- 采样 ----
$r = Req 'POST' "/projects/$projectId/runtime/sample" $null $authA
Expect '立即采样' $r.code 202 ''
$r = Req 'GET' "/projects/$projectId/runtime/stats?limit=10" $null $authA
Expect '资源采样列表' $r.code 200 ''
if (@($r.body).Count -lt 1) { Fail '采样列表为空' }

# ---- 容器日志 ----
$r = Req 'GET' "/deployments/$deploymentId/logs?tail=100" $null $authA
Expect '容器日志' $r.code 200 ''
if (@($r.body.items).Count -lt 1) { Fail '容器日志为空' }

# ---- 重启 ----
$r = Req 'POST' "/deployments/$deploymentId/restart" $null $authA
Expect '重启容器' $r.code 200 ''
Expect '重启后状态' ([string]$r.body.container_status) 'running' ''
Start-Sleep -Seconds 3
$body = (& curl.exe -s --max-time 20 -H "Host: $appHost" 'http://localhost/')
if ($body -notmatch 'RUNTIME-OK') { Fail "重启后 Traefik 访问失败：$body" }
Start-Sleep -Seconds 2

# ---- 增量采集 ----
# Traefik 的 access.log 有刷盘延迟，首次采集可能拿到 0 条；最多重试 5 次（10 秒）。
$r = Req 'POST' '/analytics/ingest' $null $authA
for ($i = 0; $i -lt 5 -and [int]$r.body.events -lt 1; $i++) {
    Start-Sleep -Seconds 2
    $r = Req 'POST' '/analytics/ingest' $null $authA
}
Expect '采集 access.log' $r.code 200 ''
if ([int]$r.body.events -lt 1) { Fail "采集事件数为 0（skipped=$($r.body.skipped)）" }
Write-Host "  ingest: events=$($r.body.events) skipped=$($r.body.skipped)"

# ---- 项目使用量 ----
$r = Req 'GET' "/projects/$projectId/usage?range=7d" $null $authA
Expect '项目使用量' $r.code 200 ''
Expect '有数据' ([bool]$r.body.has_data) $true ''
if ([int]$r.body.pv -lt 1) { Fail "PV 应 ≥1，实际 $($r.body.pv)" }
if ([int]$r.body.uv -lt 1) { Fail "UV 应 ≥1，实际 $($r.body.uv)" }
if ([int]$r.body.errors_5xx -lt 1) { Fail "应至少记录 1 个 5xx（实际 $($r.body.errors_5xx)）" }
if (@($r.body.points).Count -lt 1) { Fail '日汇总 points 为空' }
Write-Host "  usage: pv=$($r.body.pv) uv=$($r.body.uv) 5xx=$($r.body.errors_5xx) p95=$($r.body.p95_ms)ms"

# ---- 团队应用对比 ----
$r = Req 'GET' '/analytics/apps?range=7d' $null $authA
Expect '团队应用分析' $r.code 200 ''
if ([int]$r.body.total_pv -lt 1) { Fail '团队总 PV 应 ≥1' }
$found = $false
foreach ($app in @($r.body.apps)) { if ([string]$app.project_id -eq [string]$projectId) { $found = $true } }
if (-not $found) { Fail '团队分析里找不到该项目' }

# ---- 非法 range / 权限 / 跨团队 ----
$r = Req 'GET' "/projects/$projectId/usage?range=1y" $null $authA
Expect '非法 range' $r.code 422 ''

$r = Req 'POST' '/analytics/ingest' $null $authB
Expect 'member 采集' $r.code 403 ''

$r = Req 'POST' '/teams' @{ name = "D17 Other $suffix" } $authB
Expect '建 B 团队' $r.code 201 ''
$authB['X-Team-Id'] = $r.body.id
$r = Req 'GET' "/projects/$projectId/runtime" $null $authB
Expect '跨团队读运行' $r.code 404 ''
Expect '跨团队运行错误码' (ErrCode $r) 'PROJECT_NOT_FOUND' ''
$r = Req 'GET' "/projects/$projectId/usage" $null $authB
Expect '跨团队读使用量' $r.code 404 ''

# ---- 收尾 ----
$r = Req 'POST' "/deployments/$deploymentId/stop" $null $authA
Write-Host "  cleanup: stop=$($r.code)"

if ($script:failures.Count -gt 0) {
    Write-Host ''
    Write-Host "运行与使用分析自检失败 $($script:failures.Count) 项：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}
Write-Host '运行与使用分析自检通过：容器状态、采样、日志、重启、access.log 采集、使用量与团队对比、隔离。' -ForegroundColor Green
exit 0
