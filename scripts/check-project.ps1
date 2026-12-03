#requires -Version 5.1
<#
    项目管理自检（Day 4 验收）。

    只断言语义，不断言具体文案：
      - 建项目（带需求）自动 active、需求版本从 1 开始
      - 列表 / 详情 / 搜索
      - 跨团队一律 404（换 X-Team-Id 也拿不到）
      - member 可以建项目、不能删除项目（team:manage 级操作）
      - 需求版本只追加：1 → 2，latest 指向最新
      - 配置 PATCH：null 表示删除键
      - 归档后写操作 409；非法状态流转 422
      - 非法语言 422 LOCALE_UNSUPPORTED；未知技术栈键 422
      - 软删除后列表不再出现、详情 404

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-project.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-project-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp -Force | Out-Null

$script:failures = New-Object System.Collections.Generic.List[string]

function Req {
    param([string]$Method, [string]$Path, $Body, [hashtable]$Headers)
    $out = Join-Path $tmp 'body.json'
    # PS 5.1 把带引号字符串传给原生 exe 会吃掉内层引号，JSON 走文件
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

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$password = 'Check-It-123'
$authA = @{}
$authB = @{}

# 1. 两个账号 + 团队
$r = Req 'POST' '/auth/register' @{ email = "proj-a-$suffix@example.com"; password = $password; display_name = 'Proj A'; locale = 'zh-CN' }
Expect '注册 A' $r.code 201 ''
$authA.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/auth/register' @{ email = "proj-b-$suffix@example.com"; password = $password; display_name = 'Proj B'; locale = 'en' }
Expect '注册 B' $r.code 201 ''
$authB.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'POST' '/teams' @{ name = "Proj Team $suffix" } $authA
Expect '建团队' $r.code 201 ''
$teamId = $r.body.id
$authA['X-Team-Id'] = $teamId

$r = Req 'POST' '/teams' @{ name = "Proj Other $suffix" } $authA
Expect '建第二个团队' $r.code 201 ''
$otherTeamId = $r.body.id

$r = Req 'POST' "/teams/$teamId/members" @{ email = "proj-b-$suffix@example.com"; role = 'member' } $authA
Expect 'B 加入团队' $r.code 201 ''
$authB['X-Team-Id'] = $teamId

# 2. 建项目（带首版需求）
$r = Req 'POST' '/projects' @{
    name         = '客户管理系统'
    description  = '客户信息的新增、查询、修改和删除'
    locale       = 'zh-CN'
    locales      = @('zh-CN', 'en')
    tech_stack   = @{ backend = 'fastapi'; database = 'postgresql' }
    requirement  = '帮我开发一个简单的客户信息管理系统，支持客户新增、查询、修改和删除。'
} $authA
Expect '创建项目' $r.code 201 ''
$projectId = $r.body.id
Expect '首版需求后状态为 active' ([string]$r.body.status) 'active' ''
if ([string]$r.body.slug -notmatch '^[a-z0-9]([a-z0-9-]{1,62}[a-z0-9])?$') { Fail "slug 格式非法：$($r.body.slug)" }
Expect '项目 locales 保留两种语言' (@($r.body.locales).Count) 2 ''

# 3. 列表 / 详情
$r = Req 'GET' '/projects' $null $authA
Expect '项目列表状态' $r.code 200 ''
if (@($r.body.items | Where-Object { $_.id -eq $projectId }).Count -ne 1) { Fail '项目列表里找不到刚建的项目' }

$r = Req 'GET' "/projects/$projectId" $null $authA
Expect '项目详情' $r.code 200 ''
Expect '详情名称' ([string]$r.body.name) '客户管理系统' ''

$r = Req 'GET' "/projects?q=customer" $null $authA
Expect '搜索不匹配时为空' (@($r.body.items).Count) 0 ''

# 4. 跨团队：换 X-Team-Id 必须 404
$r = Req 'GET' "/projects/$projectId" $null @{ Authorization = $authA.Authorization; 'X-Team-Id' = $otherTeamId }
Expect '跨团队读取项目' $r.code 404 ''
Expect '跨团队读取错误码' (ErrCode $r) 'PROJECT_NOT_FOUND' ''

$r = Req 'GET' '/projects' $null @{ Authorization = $authA.Authorization; 'X-Team-Id' = $otherTeamId }
Expect '另一个团队的项目列表' (@($r.body.items).Count) 0 ''

# 5. 需求版本只追加
$r = Req 'GET' "/projects/$projectId/requirements/latest" $null $authA
Expect '最新需求版本' ([int]$r.body.version) 1 ''

$r = Req 'POST' "/projects/$projectId/requirements" @{ raw_text = '再加一个按手机号搜索的功能。' } $authA
Expect '追加需求' $r.code 201 ''
Expect '追加需求版本' ([int]$r.body.version) 2 ''

$r = Req 'GET' "/projects/$projectId/requirements" $null $authA
Expect '需求条数' (@($r.body.items).Count) 2 ''
Expect '最新需求在前' ([int]$r.body.items[0].version) 2 ''

# 6. 配置 PATCH：null 删键
$r = Req 'PATCH' "/projects/$projectId/configs" @{ values = @{ 'model.default' = 'gpt-4o'; 'build.args' = '--fast' } } $authA
Expect '写配置' $r.code 200 ''

$r = Req 'GET' "/projects/$projectId/configs" $null $authA
Expect '配置项数' (@($r.body.values.PSObject.Properties).Count) 2 ''

$r = Req 'PATCH' "/projects/$projectId/configs" @{ values = @{ 'build.args' = $null } } $authA
Expect '删配置' $r.code 200 ''
$r = Req 'GET' "/projects/$projectId/configs" $null $authA
Expect '删键后配置项数' (@($r.body.values.PSObject.Properties).Count) 1 ''

# 7. 归档后写操作 409
$r = Req 'PATCH' "/projects/$projectId" @{ status = 'archived' } $authA
Expect '归档' $r.code 200 ''

$r = Req 'POST' "/projects/$projectId/requirements" @{ raw_text = '归档后不该能加需求。' } $authA
Expect '归档后追加需求' $r.code 409 ''
Expect '归档后追加需求错误码' (ErrCode $r) 'PROJECT_ARCHIVED' ''

$r = Req 'PATCH' "/projects/$projectId" @{ name = '归档后改名' } $authA
Expect '归档后改名' $r.code 409 ''

# 8. 非法状态流转 422
$r = Req 'PATCH' "/projects/$projectId" @{ status = 'draft' } $authA
Expect '归档 → draft 非法' $r.code 422 ''
Expect '非法流转错误码' (ErrCode $r) 'VALIDATION_FAILED' ''

$r = Req 'PATCH' "/projects/$projectId" @{ status = 'active' } $authA
Expect '恢复为 active' $r.code 200 ''

# 9. 非法语言 / 未知技术栈键
$r = Req 'POST' '/projects' @{ name = '语言非法'; locale = 'xx-YY' } $authA
Expect '非法语言' $r.code 422 ''
Expect '非法语言错误码' (ErrCode $r) 'LOCALE_UNSUPPORTED' ''

$r = Req 'POST' '/projects' @{ name = '技术栈非法'; tech_stack = @{ kubernetes = 'yes' } } $authA
Expect '未知技术栈键' $r.code 422 ''

# 10. 权限：member 能建不能删
$r = Req 'POST' '/projects' @{ name = "B 的项目 $suffix" } $authB
Expect 'member 建项目' $r.code 201 ''
$projectB = $r.body.id
Expect '无需求时状态为 draft' ([string]$r.body.status) 'draft' ''

$r = Req 'DELETE' "/projects/$projectB" $null $authB
Expect 'member 删项目' $r.code 403 ''
Expect 'member 删项目错误码' (ErrCode $r) 'TEAM_ROLE_INSUFFICIENT' ''

# 11. 软删除
$r = Req 'DELETE' "/projects/$projectB" $null $authA
Expect 'owner 删项目' $r.code 204 ''
$r = Req 'GET' "/projects/$projectB" $null $authA
Expect '删除后详情' $r.code 404 ''
$r = Req 'GET' '/projects' $null $authA
if (@($r.body.items | Where-Object { $_.id -eq $projectB }).Count -ne 0) { Fail '软删除的项目仍出现在列表里' }

Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue

if ($script:failures.Count -gt 0) {
    Write-Host "项目管理自检失败 $($script:failures.Count) 项：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host " - $_" -ForegroundColor Red }
    exit 1
}
Write-Host "项目管理自检通过：需求版本栈/状态机/软删除/跨团队隔离/RBAC/配置" -ForegroundColor Green
exit 0
