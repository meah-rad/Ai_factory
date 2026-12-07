#requires -Version 5.1
<#
    M08 部署回滚 + 资源限制 + 清理策略自检（Day 18 验收）。

    真实走一遍：构建 v1 -> 部署 v1 -> 构建 v2 -> 部署 v2（旧容器被删除）-> 启动旧容器失败 ->
    回滚到 v1（以旧镜像新建 revision 3）-> 端口与 Traefik 都返回 v1 内容 ->
    当前版本不可回滚 / 跨团队 404 / 未知部署 404 -> 容器资源限制 -> 巡检 dry-run。

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day18.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d18-' + [guid]::NewGuid().ToString('N'))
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

function DockerInspect {
    param([string]$Format, [string]$Name)
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $value = (& docker inspect -f $Format $Name 2>$null)
    $ErrorActionPreference = $previous
    return ([string]$value).Trim()
}

function WaitContains {
    param([string]$Url, [string]$Pattern, [string]$HostHeader = '', [int]$Seconds = 45)
    $deadline = (Get-Date).AddSeconds($Seconds)
    $last = ''
    while ((Get-Date) -lt $deadline) {
        if ($HostHeader) {
            $last = (& curl.exe -s --max-time 8 -H "Host: $HostHeader" $Url) -join "`n"
        } else {
            $last = (& curl.exe -s --max-time 8 $Url) -join "`n"
        }
        if ($last -match $Pattern) { return $true }
        Start-Sleep -Milliseconds 800
    }
    if ($last) { Write-Host ('  last body: ' + $last.Substring(0, [Math]::Min(300, $last.Length))) }
    return $false
}

function BuildAndWait {
    param([string]$ProjectId, [hashtable]$Headers, [string]$Label)
    $r = Req 'POST' "/projects/$ProjectId/builds" $null $Headers
    Expect "$Label 触发构建" $r.code 202 ''
    $built = WaitBuild $r.body.id $Headers
    if (-not $built) { return $null }
    if ([string]$built.body.status -ne 'succeeded') {
        $log = [string]$built.body.build_log
        if ($log) { Write-Host ('  build log tail: ' + $log.Substring([Math]::Max(0, $log.Length - 500))) }
        Fail "$Label 构建未成功（$([string]$built.body.status)）"
        return $null
    }
    return $built
}

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$password = 'Check-It-123'
$authA = @{}
$authB = @{}

$r = Req 'POST' '/auth/register' @{ email = "d18-a-$suffix@example.com"; password = $password; display_name = 'D18 A'; locale = 'zh-CN' }
Expect '注册 A' $r.code 201 ''
$authA.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/auth/register' @{ email = "d18-b-$suffix@example.com"; password = $password; display_name = 'D18 B'; locale = 'en' }
Expect '注册 B' $r.code 201 ''
$authB.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/teams' @{ name = "D18 Team $suffix" } $authA
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$authA['X-Team-Id'] = $teamId

$r = Req 'POST' "/teams/$teamId/members" @{ email = "d18-b-$suffix@example.com"; role = 'member' } $authA
Expect 'B 加入团队' $r.code 201 ''
$authB['X-Team-Id'] = $teamId

$r = Req 'POST' '/projects' @{ name = 'Day18 回滚验收'; description = '旧镜像新建部署'; locale = 'zh-CN'; requirement = '一个能返回版本号的 Python 服务' } $authA
Expect '建项目' $r.code 201 ''
$projectId = $r.body.id
Write-Host "  project=$([string]$r.body.slug)"

$r = Req 'POST' "/projects/$projectId/workspace" $null $authA
Expect '初始化工作区' $r.code 201 ''

function WriteApp([string]$Version) {
    $code = @"
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"DEPLOY-$Version")


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
"@
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Stop'
    $r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'app.py'; content = $code } $authA
    Expect "写 app.py ($Version)" $r.code 200 ''
    $r = Req 'PUT' "/projects/$projectId/workspace/file" @{ path = 'requirements.txt'; content = '# stdlib only' } $authA
    Expect "写 requirements.txt ($Version)" $r.code 200 ''
    $ErrorActionPreference = $prev
}

# ---- v1：构建并部署 ----
WriteApp 'V1'
$built1 = BuildAndWait $projectId $authA 'v1'
if (-not $built1) { exit 1 }
$tag1 = [string]$built1.body.tag
Write-Host "  image1=$tag1"

$appHost = "day18-$suffix.apps.localhost"
$r = Req 'PUT' "/projects/$projectId/deploy-target" @{
    kind = 'traefik'
    app_host = $appHost
    image_ref = $tag1
    env = @{ APP_ENV = 'check'; REVISION = 'v1' }
    enabled = $true
} $authA
Expect '保存部署目标' $r.code 200 ''
$targetPort = [int]$r.body.port
Write-Host "  target=$appHost port=$targetPort"

$r = Req 'POST' "/projects/$projectId/deployments" @{ image_ref = $tag1 } $authA
Expect '部署 v1' $r.code 202 ''
$dep1Id = [string]$r.body.id
$dep1 = WaitDeploy $dep1Id $authA
if (-not $dep1 -or [string]$dep1.body.status -ne 'deployed') {
    Fail "v1 部署未成功（$([string]$dep1.body.status)）"
    exit 1
}
$c1 = [string]$dep1.body.container_name
Write-Host "  v1 $c1 rev=$([int]$dep1.body.revision)"
if (-not (WaitContains "http://localhost:$targetPort/" 'DEPLOY-V1')) { Fail 'v1 端口在 45 秒内未返回 V1' }

# ---- 资源限制真的注入到容器 ----
$mem = DockerInspect '{{.HostConfig.Memory}}' $c1
$swap = DockerInspect '{{.HostConfig.MemorySwap}}' $c1
$nano = DockerInspect '{{.HostConfig.NanoCpus}}' $c1
$pids = DockerInspect '{{.HostConfig.PidsLimit}}' $c1
Expect '容器内存限制' $mem '24427626496' ''
Expect '容器内存+swap 限制' $swap '24427626496' ''
Expect '容器 CPU 限制' $nano '10000000000' ''
Expect '容器 PIDs 限制' $pids '512' ''
Write-Host "  limits mem=$mem cpu=$nano pids=$pids"

# ---- v2：构建并部署，成功后旧容器应被删除 ----
WriteApp 'V2'
$built2 = BuildAndWait $projectId $authA 'v2'
if (-not $built2) { exit 1 }
$tag2 = [string]$built2.body.tag
$r = Req 'POST' "/projects/$projectId/deployments" @{ build_id = $built2.body.id } $authA
Expect '部署 v2' $r.code 202 ''
$dep2Id = [string]$r.body.id
$dep2 = WaitDeploy $dep2Id $authA
if (-not $dep2 -or [string]$dep2.body.status -ne 'deployed') {
    Fail "v2 部署未成功（$([string]$dep2.body.status) / $([string]$dep2.body.error_code)）"
    exit 1
}
$c2 = [string]$dep2.body.container_name
Write-Host "  v2 $c2 rev=$([int]$dep2.body.revision)"
if (-not (WaitContains "http://localhost:$targetPort/" 'DEPLOY-V2')) { Fail 'v2 端口在 45 秒内未返回 V2' }

$state1 = DockerInspect '{{.State.Status}}' $c1
Expect 'v1 旧容器已删除' $state1 '' ''
$r = Req 'GET' "/deployments/$dep1Id" $null $authA
Expect 'v1 记录仍保留' $r.code 200 ''
Expect 'v1 状态' ([string]$r.body.status) 'stopped' ''

# ---- 有运行中版本时，不允许启动旧版本（单实例保护） ----
$r = Req 'POST' "/deployments/$dep1Id/start" $null $authA
Expect '有运行版本时启动旧版本被拒绝' $r.code 422 ''
Expect '单实例保护错误码' (ErrCode $r) 'VALIDATION_FAILED' ''

# ---- 回滚到 v1 ----
$r = Req 'POST' "/deployments/$dep1Id/rollback" $null $authA
Expect '回滚到 v1' $r.code 202 ''
if ($r.code -eq 202) {
    Expect '回滚使用 v1 镜像' ([string]$r.body.image_ref) $tag1 ''
    Expect '回滚来源' ([string]$r.body.rolled_back_from) $dep1Id ''
    Expect '回滚版本号' ([int]$r.body.revision) 3 ''
    $dep3Id = [string]$r.body.id
    $dep3 = WaitDeploy $dep3Id $authA
    if (-not $dep3 -or [string]$dep3.body.status -ne 'deployed') {
        $log = [string]$dep3.body.log
        if ($log) { Write-Host ('  rollback log tail: ' + $log.Substring([Math]::Max(0, $log.Length - 600))) }
        Fail "回滚部署未成功（$([string]$dep3.body.status) / $([string]$dep3.body.error_code)）"
    } else {
        $c3 = [string]$dep3.body.container_name
        Write-Host "  rollback $c3 rev=$([int]$dep3.body.revision) -> v1"
        Expect '回滚后端口返回 v1' (WaitContains "http://localhost:$targetPort/" 'DEPLOY-V1') $true ''
        Expect '回滚后 Traefik 返回 v1' (WaitContains 'http://localhost/' 'DEPLOY-V1' $appHost) $true ''
        Expect '回滚后 v2 容器被删除' (DockerInspect '{{.State.Status}}' $c2) '' ''
        $r = Req 'GET' "/deployments/$dep3Id" $null $authA
        Expect '回滚详情保留来源' ([string]$r.body.rolled_back_from) $dep1Id ''

        # 当前运行版本不允许再回滚到自己
        $r = Req 'POST' "/deployments/$dep3Id/rollback" $null $authA
        Expect '当前版本回滚被拒绝' $r.code 422 ''
        Expect '当前版本回滚错误码' (ErrCode $r) 'VALIDATION_FAILED' ''

        # ---- 巡检 dry-run：后端计算 keep 清单，当前容器应保留且不删除任何东西 ----
        $prev = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $patrolOut = (& docker compose exec -T backend python -c "import asyncio,json,logging; logging.disable(logging.CRITICAL); from app.modules.m08_release.service.deploy_maintenance import patrol; print('PATROL_JSON'+json.dumps(asyncio.run(patrol(apply=False))))" 2>&1) | Out-String
        $ErrorActionPreference = $prev
        $match = [regex]::Match($patrolOut, 'PATROL_JSON(\{.*\})', 'Singleline')
        if (-not $match.Success) { Fail "巡检返回无法解析：$patrolOut" }
        try {
            $patrol = $match.Groups[1].Value | ConvertFrom-Json
            Expect '巡检是 dry-run' ([bool]$patrol.dry_run) $true ''
            Expect '巡检保留清单非空' ([int]$patrol.kept -ge 1) $true ''
            # 环境里可能残留前序自检的容器/路由；这里只断言「当前版本没有被误判为孤儿」。
            $orphanNames = @($patrol.containers | ForEach-Object { $_.name })
            if ($orphanNames -contains $c3) { Fail "dry-run 把当前容器当成孤儿：$c3" }
            if (@($patrol.routes) -contains "$c3.yml") { Fail "dry-run 把当前路由当成孤儿：$c3.yml" }
            foreach ($n in $orphanNames) { if ($n -notmatch '^aif-app-') { Fail "孤儿容器名不合法：$n" } }
            if (@($patrol.removed_containers).Count -ne 0) { Fail 'dry-run 不应删除容器' }
            if (@($patrol.removed_routes).Count -ne 0) { Fail 'dry-run 不应删除路由' }
        } catch {
            Fail "巡检返回无法解析：$patrolOut"
        }

        # ---- 收尾：停掉当前版本后，启动已清理的 v1 必须给出 404 ----
        $r = Req 'POST' "/deployments/$dep3Id/stop" $null $authA
        Expect '停止当前版本' $r.code 200 ''
        $r = Req 'POST' "/deployments/$dep1Id/start" $null $authA
        Expect '启动已清理容器' $r.code 404 ''
        Expect '启动已清理容器错误码' (ErrCode $r) 'CONTAINER_NOT_FOUND' ''

        # 删除验收容器与路由，避免污染下一次巡检
        $prev = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        & docker rm -f $c3 2>&1 | Out-Null
        & docker compose exec -T builder sh -c "rm -f /traefik/dynamic/$c3.yml /traefik/dynamic/$c3.yml.off" 2>&1 | Out-Null
        $ErrorActionPreference = $prev
    }
}

# ---- 跨团队与未知部署 ----
$r = Req 'POST' '/teams' @{ name = "D18 Other $suffix" } $authB
Expect 'B 建自己的团队' $r.code 201 ''
$authB['X-Team-Id'] = $r.body.id

$r = Req 'POST' "/deployments/$dep1Id/rollback" $null $authB
Expect '跨团队回滚' $r.code 404 ''
Expect '跨团队回滚错误码' (ErrCode $r) 'DEPLOYMENT_NOT_FOUND' ''

$r = Req 'POST' '/deployments/00000000-0000-0000-0000-000000000000/rollback' $null $authA
Expect '未知部署回滚' $r.code 404 ''
Expect '未知部署回滚错误码' (ErrCode $r) 'DEPLOYMENT_NOT_FOUND' ''

# ---- 平台容器资源限制 ----
$builderNano = DockerInspect '{{.HostConfig.NanoCpus}}' 'aif-builder'
$builderMem = DockerInspect '{{.HostConfig.Memory}}' 'aif-builder'
Expect 'builder CPU limits' $builderNano '2000000000' ''
Expect 'builder 内存 limits' $builderMem '4294967296' ''

if ($script:failures.Count -gt 0) {
    Write-Host ''
    Write-Host "回滚与资源限制自检失败 $($script:failures.Count) 项：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
    exit 1
}
Write-Host 'Day18 自检通过：旧容器清理、回滚新建部署、端口/Traefik 回到 v1、资源限制、巡检 dry-run、团队隔离。' -ForegroundColor Green
exit 0
