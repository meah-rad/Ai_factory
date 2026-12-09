#requires -Version 5.1
<#
    M08 部署中心自检（Day 16 验收）。

    真实走一遍：初始化工作区 -> 写 Python 应用 -> 构建镜像 v1 -> 配置部署目标 ->
    触发部署 -> builder 用 docker 启动容器 -> 轮询到 deployed ->
    断言端口/URL/容器状态/Traefik 路由 -> 停止/启动 -> 第二次部署 revision=2 ->
    团队隔离与错误码。

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day16.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d16-' + [guid]::NewGuid().ToString('N'))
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

$r = Req 'POST' '/auth/register' @{ email = "d16-a-$suffix@example.com"; password = $password; display_name = 'D16 A'; locale = 'zh-CN' }
Expect '注册 A' $r.code 201 ''
$authA.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/auth/register' @{ email = "d16-b-$suffix@example.com"; password = $password; display_name = 'D16 B'; locale = 'en' }
Expect '注册 B' $r.code 201 ''
$authB.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/teams' @{ name = "D16 Team $suffix" } $authA
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$authA['X-Team-Id'] = $teamId

$r = Req 'POST' "/teams/$teamId/members" @{ email = "d16-b-$suffix@example.com"; role = 'member' } $authA
Expect 'B 加入团队' $r.code 201 ''
$authB['X-Team-Id'] = $teamId

$r = Req 'POST' '/projects' @{ name = 'Day16 部署中心'; description = '真实容器部署'; locale = 'zh-CN'; requirement = '一个最小的 Python 服务' } $authA
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id
$projectSlug = [string]$r.body.slug
Write-Host "  project=$projectSlug"

$r = Req 'POST' "/projects/$projectId/workspace" $null $authA
Expect '初始化工作区' $r.code 201 ''

$appCode = @"
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"DEPLOY-OK")


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
"@
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'app.py'; content = $appCode } $authA
Expect '写 app.py' $r.code 200 ''
$r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'requirements.txt'; content = '# stdlib only' } $authA
Expect '写 requirements.txt' $r.code 200 ''

# ---- 先构建一个镜像 ----
$r = Req 'POST' "/projects/$projectId/builds" $null $authA
Expect '触发构建' $r.code 202 ''
$buildId = $r.body.id
$buildTag = [string]$r.body.tag
$built = WaitBuild $buildId $authA
if ($built) {
    if ([string]$built.body.status -ne 'succeeded') {
        $log = [string]$built.body.build_log
        if ($log) { Write-Host ('  build log tail: ' + ($log.Substring([Math]::Max(0, $log.Length - 500)))) }
        Fail "构建未成功（$([string]$built.body.status)）"
        exit 1
    }
    Write-Host "  image=$buildTag"
}

# ---- 初始 plan ----
$r = Req 'GET' "/projects/$projectId/deployment-plan" $null $authA
Expect '部署计划' $r.code 200 ''
Expect '初始无目标' ($null -eq $r.body.target) $true ''
if (@($r.body.images) -notcontains $buildTag) { Fail '部署计划里没有刚构建的镜像' }
$appHost = "day16-$suffix.apps.localhost"

# ---- 保存部署目标 ----
$r = Req 'PUT' "/projects/$projectId/deploy-target" @{
    kind = 'traefik'
    app_host = $appHost
    image_ref = $buildTag
    env = @{ APP_ENV = 'check'; FEATURE = 'on' }
    enabled = $true
} $authA
Expect '保存部署目标' $r.code 200 ''
$targetPort = [int]$r.body.host_port
if ($targetPort -lt 14100 -or $targetPort -gt 16100) { Fail "宿主机端口不在 14100–16100：$targetPort" }
Expect '目标域名' ([string]$r.body.app_host) $appHost ''
Write-Host "  target=$appHost port=$targetPort"

# ---- 触发部署 ----
$r = Req 'POST' "/projects/$projectId/deployments" @{ image_ref = $buildTag } $authA
Expect '触发部署' $r.code 202 ''
$deploymentId = $r.body.id
$deployment = WaitDeploy $deploymentId $authA
if (-not $deployment) { exit 1 }
$status = [string]$deployment.body.status
if ($status -ne 'deployed') {
    $log = [string]$deployment.body.log
    if ($log) { Write-Host ('  deploy log tail: ' + ($log.Substring([Math]::Max(0, $log.Length - 600)))) }
    Fail "部署未成功（$status / $([string]$deployment.body.error_code)）"
    exit 1
}
Expect '部署版本' ([int]$deployment.body.revision) 1 ''
Expect '部署端口' ([int]$deployment.body.port) $targetPort ''
Expect '部署 URL' ([string]$deployment.body.url) "http://$appHost" ''
$containerName = [string]$deployment.body.container_name
if ($containerName -notmatch '^aif-app-') { Fail "容器名不符合约定：$containerName" }
Write-Host "  deployed $containerName -> http://localhost:$targetPort (rev $($deployment.body.revision))"

# ---- 直接访问容器端口 ----
$direct = (& curl.exe -s --max-time 15 "http://localhost:$targetPort/")
if ($direct -notmatch 'DEPLOY-OK') { Fail "容器返回内容不对：$direct" }

# ---- 通过 Traefik 路由访问 ----
$viaTraefik = (& curl.exe -s --max-time 20 -H "Host: $appHost" 'http://localhost/')
if ($viaTraefik -notmatch 'DEPLOY-OK') { Fail "Traefik 返回内容不对：$viaTraefik" }

# ---- 宿主机上容器真的在跑，且带 label ----
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$state = (& docker inspect -f '{{.State.Status}}' $containerName 2>$null)
$labelsJson = (& docker inspect -f '{{json .Config.Labels}}' $containerName 2>$null)
$ErrorActionPreference = $previous
Expect '容器状态' ([string]$state).Trim() 'running' ''
$labels = $null
if ($labelsJson) { try { $labels = ($labelsJson -join '') | ConvertFrom-Json } catch { } }
$traefikEnabled = if ($labels) { [string]$labels.'traefik.enable' } else { '' }
Expect 'traefik label' $traefikEnabled 'true' ''

# ---- 停止 / 启动 ----
$r = Req 'POST' "/deployments/$deploymentId/stop" $null $authA
Expect '停止部署' $r.code 200 ''
Expect '停止后状态' ([string]$r.body.status) 'stopped' ''
$previous = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
$state = (& docker inspect -f '{{.State.Status}}' $containerName 2>$null)
$ErrorActionPreference = $previous
Expect '停止后容器状态' ([string]$state).Trim() 'exited' ''

$r = Req 'POST' "/deployments/$deploymentId/start" $null $authA
Expect '启动部署' $r.code 200 ''
Expect '启动后状态' ([string]$r.body.status) 'deployed' ''
$again = (& curl.exe -s --max-time 15 "http://localhost:$targetPort/")
if ($again -notmatch 'DEPLOY-OK') { Fail "重启后返回内容不对：$again" }

# ---- 第二次部署：revision=2 ----
$r = Req 'POST' "/projects/$projectId/deployments" @{ build_id = $buildId } $authA
Expect '第二次部署' $r.code 202 ''
Expect '第二次版本' ([int]$r.body.revision) 2 ''
$second = WaitDeploy $r.body.id $authA
if ($second) {
    Expect '第二次状态' ([string]$second.body.status) 'deployed' ''
    $url2 = (& curl.exe -s --max-time 15 "http://localhost:$targetPort/")
    if ($url2 -notmatch 'DEPLOY-OK') { Fail "第二次部署后内容不对：$url2" }
}

# ---- 列表 / 跨团队 / 冲突 / 非法镜像 ----
$r = Req 'GET' "/projects/$projectId/deployments" $null $authA
Expect '部署列表' $r.code 200 ''
if (@($r.body.items).Count -lt 2) { Fail '部署列表少于 2 条' }
Expect '列表首条是最新部署' ([int]@($r.body.items)[0].revision) 2 ''

$r = Req 'GET' "/deployments/$deploymentId" $null $authB
Expect 'member 读部署' $r.code 200 ''

$r = Req 'GET' '/deployments/00000000-0000-0000-0000-000000000000' $null $authA
Expect '不存在的部署' $r.code 404 ''
Expect '不存在部署错误码' (ErrCode $r) 'DEPLOYMENT_NOT_FOUND' ''

$r = Req 'POST' "/projects/$projectId/deployments" @{ image_ref = 'aifactory/apps/nope:v99' } $authA
Expect '非法镜像' $r.code 422 ''
Expect '非法镜像错误码' (ErrCode $r) 'DEPLOY_IMAGE_MISSING' ''

# 另一个团队的项目，抢占同一个域名
$r = Req 'POST' '/teams' @{ name = "D16 Other $suffix" } $authB
Expect '建 B 团队' $r.code 201 ''
$authB['X-Team-Id'] = $r.body.id
$r = Req 'POST' '/projects' @{ name = 'Day16 冲突'; description = '域名冲突'; locale = 'en'; requirement = 'x' } $authB
Expect '建 B 项目' $r.code 201 ''
$otherProjectId = $r.body.id
$r = Req 'PUT' "/projects/$otherProjectId/deploy-target" @{ kind = 'traefik'; app_host = $appHost; env = @{}; enabled = $true } $authB
Expect '域名冲突' $r.code 409 ''
Expect '域名冲突错误码' (ErrCode $r) 'DEPLOY_TARGET_CONFLICT' ''

$r = Req 'GET' "/deployments/$deploymentId" $null $authB
Expect '跨团队读部署' $r.code 404 ''
Expect '跨团队部署错误码' (ErrCode $r) 'DEPLOYMENT_NOT_FOUND' ''
$r = Req 'POST' "/projects/$projectId/deployments" @{ image_ref = $buildTag } $authB
Expect '跨团队触发部署' $r.code 404 ''
Expect '跨团队触发错误码' (ErrCode $r) 'PROJECT_NOT_FOUND' ''

# ---- 收尾：停掉验收容器 ----
$r = Req 'POST' "/deployments/$($second.body.id)/stop" $null $authA
Write-Host "  cleanup: stop=$($r.code)"

if ($script:failures.Count -gt 0) {
    Write-Host ''
    Write-Host "部署中心自检失败 $($script:failures.Count) 项：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}
Write-Host '部署中心自检通过：真实容器部署、Traefik 路由、端口分配、停止/启动、版本自增、团队隔离。' -ForegroundColor Green
exit 0
