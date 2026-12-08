#requires -Version 5.1
<#
    Day 28 自检：小规模 API 并发 + 复用已有应用镜像的 1–2 容器并发 + 日志轮转 + 保留清理 + 索引。
    - API：6 并发 / 120 请求，错误必须为 0，p95 给宽松上限
    - 应用：复用本机已有 aifactory/apps/*:vN 镜像，仅部署 2 个容器
    - 日志：copy-truncate 后 access.log 归零且归档数受控
    - 保留：插入 90 天前访问事件，POST /analytics/retention 删除
    用法：powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day28.ps1
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$root = Split-Path -Parent $PSScriptRoot
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-d28-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp -Force | Out-Null
$script:failures = New-Object System.Collections.Generic.List[string]
$script:containerNames = New-Object System.Collections.Generic.List[string]

function Req {
    param([string]$Method, [string]$Path, $Body, [hashtable]$Headers)
    $out = Join-Path $tmp 'body.json'
    $url = if ($Path -match '^https?://') { $Path } else { "$base$Path" }
    $cmd = @('-s', '-o', $out, '-w', '%{http_code}', '-X', $Method, $url)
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
function LessThan($label, $actual, $limit) {
    if ([double]$actual -ge [double]$limit) { Fail "$label：期望 < $limit，实际 $actual" }
}

function Run-Bench([string[]]$arguments) {
    $all = @($arguments) + @('--team', $teamId)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & docker compose -f (Join-Path $root 'docker-compose.yml') cp (Join-Path $PSScriptRoot 'bench_day28.py') backend:/tmp/bench_day28.py 2>&1 | Out-Null
    $text = (& docker compose -f (Join-Path $root 'docker-compose.yml') exec -T backend python /tmp/bench_day28.py @all 2>&1 | Out-String)
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    $line = ($text -split "`n" | Where-Object { $_.Trim().StartsWith('{') } | Select-Object -Last 1)
    if (-not $line) { throw "压测脚本无 JSON 输出（exit=$code）：$text" }
    $result = $line | ConvertFrom-Json
    if ($code -ne 0) { Fail "压测脚本退出码 $code" }
    return $result
}

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$email = "d28-$suffix@example.com"
$r = Req 'POST' '/auth/register' @{ email = $email; password = 'Check-It-123'; display_name = 'D28 Owner'; locale = 'zh-CN' }
Expect '注册' $r.code 201 ''
$auth = @{ Authorization = "Bearer $($r.body.tokens.access_token)" }
$r = Req 'POST' '/teams' @{ name = "D28 Team $suffix" } $auth
Expect '建团队' $r.code 201 ''
$auth['X-Team-Id'] = $r.body.id
$teamId = $r.body.id
$userId = Sql "select id from m01_users where email = '$email';"

$images = @(& docker images --format '{{.Repository}}:{{.Tag}}' | Where-Object { $_ -match '^aifactory/apps/.+:v[0-9]+$' })
if ($images.Count -lt 2) { throw '本机可复用的 aifactory/apps 镜像不足 2 个' }
Write-Host "复用镜像：$($images[0]) , $($images[1])"

$projects = @()
try {
    # 两个小项目，只为并发访问各部署一个已有镜像容器。
    $i = 0
    foreach ($name in @("D28 Bench A $suffix", "D28 Bench B $suffix")) {
        $img = $images[$i]
        $i++
        # 用本项目唯一 tag 复用已有镜像层（只加 tag，不新增镜像层/容器）。
        $tag = "aifactory/apps/d28-bench-${suffix}-${i}:v1"
        & docker tag $img $tag
        if ($LASTEXITCODE -ne 0) { throw "打 tag 失败：$img -> $tag" }
        $r = Req 'POST' '/projects' @{ name = $name } $auth
        Expect "建项目 $name" $r.code 201 ''
        $projectId = $r.body.id
        $r = Req 'PUT' "/projects/$projectId/deploy-target" @{ kind = 'traefik' } $auth
        Expect "部署目标 $name" $r.code 200 ''
        # 复用已有镜像：补一条成功构建记录，部署链路按构建记录校验镜像归属。
        $buildId = Sql "insert into m08_images (team_id, project_id, version, tag, dockerfile, status, build_log, size_bytes, duration_ms, created_by, finished_at) values ('$teamId', '$projectId', 1, '$tag', 'FROM scratch', 'succeeded', '', 0, 0, '$userId', now()) returning id;"
        $r = Req 'POST' "/projects/$projectId/deployments" @{ build_id = $buildId } $auth
        Expect "部署 $name" $r.code 202 ''
        $depId = $r.body.id
        $deadline = (Get-Date).AddSeconds(90)
        $dep = $null
        while ((Get-Date) -lt $deadline) {
            $g = Req 'GET' "/deployments/$depId" $null $auth
            if ($g.body.status -eq 'deployed') { $dep = $g.body; break }
            if ($g.body.status -eq 'failed') { throw "部署 $name 失败：$($g.body.log)" }
            Start-Sleep -Seconds 2
        }
        if (-not $dep) { throw "部署 $name 超时" }
        Write-Host "容器 $($dep.container_name) url=$($dep.url)"
        $script:containerNames.Add($dep.container_name)
        $projects += [pscustomobject]@{ id = $projectId; host = ([uri]$dep.url).Host }
    }

    # A. API 小并发
    $api = Run-Bench @('api', '--email', $email, '--password', 'Check-It-123', '--requests', '120', '--concurrency', '6')
    Write-Host ("API: {0} req, {1} err, {2} rps, p95 {3}ms" -f $api.requests, $api.errors, $api.rps, $api.p95_ms)
    Expect 'API 并发错误数' $api.errors 0 ''
    LessThan 'API p95' $api.p95_ms 3000
    if ([double]$api.rps -le 0) { Fail 'API rps 非正数' }

    # B. 两容器并发（走 Traefik，不新增容器）
    $hosts = ($projects | ForEach-Object { $_.host }) -join ','
    $apps = Run-Bench @('hosts', '--hosts', $hosts, '--requests', '24', '--concurrency', '4')
    Write-Host ("APPS: {0} req, {1} err, {2} rps, p95 {3}ms" -f $apps.requests, $apps.errors, $apps.rps, $apps.p95_ms)
    Expect '应用并发错误数' $apps.errors 0 ''
    LessThan '应用 p95' $apps.p95_ms 3000

    # C. 日志轮转 + 指标
    & (Join-Path $PSScriptRoot 'rotate-traefik-log.ps1') -Keep 3 | Out-Host
    if ($LASTEXITCODE -ne 0) { Fail '日志轮转退出码非 0' }
    $r = Req 'GET' 'http://localhost:8000/metrics' $null $null
    if ($r.code -ne 200) { Fail "metrics 状态码 $($r.code)" }
    if ($r.raw -notmatch 'aif_traefik_access_log_bytes 0') { Fail 'metrics 未反映轮转后的日志大小' }
    if ($r.raw -notmatch 'aif_traefik_access_log_alert') { Fail 'metrics 缺少日志告警指标' }
    if ($r.raw -notmatch 'aif_traefik_malformed_lines') { Fail 'metrics 缺少解析失败指标' }

    # D. 访问事件保留清理
    $oldId = Sql "INSERT INTO m11_visit_events (team_id, project_id, ts, method, path, status, duration_ms, bytes_out, ip_hash, ua_family, referer_host, session_id) VALUES ('$teamId','$($projects[0].id)', now() - interval '90 days', 'GET', '/old', 200, 1, 0, '', '', '', '') RETURNING id;"
    $r = Req 'POST' '/analytics/retention' @{ days = 30 } $auth
    Expect '保留清理接口' $r.code 200 ''
    if ($r.body.removed -lt 1) { Fail "保留清理未删除数据：$($r.body.removed)" }
    $left = Sql "SELECT count(*) FROM m11_visit_events WHERE id = $oldId;"
    Expect '旧访问事件已删除' $left '0' ''

    # E. 索引存在
    $index = Sql "SELECT count(*) FROM pg_indexes WHERE indexname = 'ix_m02_projects_team_created';"
    Expect '项目列表索引' $index '1' ''
} finally {
    foreach ($container in $script:containerNames) {
        $prev = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        & docker rm -f $container 2>&1 | Out-Null
        & docker exec aif-traefik sh -c "rm -f /etc/traefik/dynamic/$container.yml /etc/traefik/dynamic/$container.yml.off" 2>&1 | Out-Null
        $ErrorActionPreference = $prev
    }
    foreach ($project in $projects) {
        $prev = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        & curl.exe -s -o NUL -X DELETE "$base/projects/$($project.id)" -H "Authorization: $($auth.Authorization)" -H "X-Team-Id: $teamId" | Out-Null
        $ErrorActionPreference = $prev
    }
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

if ($script:failures.Count -gt 0) {
    Write-Host "Day28 自检失败 $($script:failures.Count) 项：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host " - $_" -ForegroundColor Red }
    exit 1
}
Write-Host 'Day28 自检通过' -ForegroundColor Green
exit 0
