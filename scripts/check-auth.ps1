#requires -Version 5.1
<#
    认证与权限自检（Day 3 验收）。

    只断言"安全语义"，不断言具体文案：
      - 注册 / 重复邮箱 / 弱密码
      - 登录 / 错误密码
      - 无令牌访问
      - refresh 轮换 + 旧令牌重放（复用检测）
      - 跨团队访问一律 404、成员权限不足 403、最后一名 owner 不可降级
      - 连续失败触发 429 且带 Retry-After

    用法： powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-auth.ps1
    退出码：0 通过；1 失败
#>

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$base = 'http://localhost:8000/api/v1'
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) ('aif-auth-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp -Force | Out-Null

$script:failures = New-Object System.Collections.Generic.List[string]

function Req {
    param([string]$Method, [string]$Path, $Body, [hashtable]$Headers)
    $out = Join-Path $tmp 'body.json'
    # PS 5.1 把带引号字符串传给原生 exe 会吃掉内层引号，JSON 走文件
    $cmd = @('-s', '-o', $out, '-D', (Join-Path $tmp 'headers.txt'), '-w', '%{http_code}', '-X', $Method, "$base$Path")
    if ($null -ne $Body) {
        $reqFile = Join-Path $tmp 'req.json'
        [System.IO.File]::WriteAllText($reqFile, ($Body | ConvertTo-Json -Compress -Depth 6), (New-Object System.Text.UTF8Encoding($false)))
        $cmd += @('-H', 'Content-Type: application/json', '--data-binary', "@$reqFile")
    }
    if ($Headers) { foreach ($k in $Headers.Keys) { $cmd += @('-H', "$k`: $($Headers[$k])") } }
    $code = [int](& curl.exe @cmd)
    $raw = if (Test-Path $out) { [System.IO.File]::ReadAllText($out, [System.Text.Encoding]::UTF8) } else { '' }
    $parsed = $null
    if ($raw) { try { $parsed = $raw | ConvertFrom-Json } catch { $parsed = $raw } }
    $headersRaw = if (Test-Path (Join-Path $tmp 'headers.txt')) { [System.IO.File]::ReadAllText((Join-Path $tmp 'headers.txt')) } else { '' }
    return [pscustomobject]@{ code = $code; body = $parsed; headers = $headersRaw }
}

function Fail($msg) { $script:failures.Add($msg) }

function Expect($label, $actual, $expected, $extra) {
    if ($actual -ne $expected) { Fail "$label：期望 $expected，实际 $actual $extra" }
}

function ErrCode($r) { if ($r.body -and $r.body.error) { [string]$r.body.error.code } else { '' } }

$suffix = [guid]::NewGuid().ToString('N').Substring(0, 8)
$emailA = "check-a-$suffix@example.com"
$emailB = "check-b-$suffix@example.com"
$password = 'Check-It-123'

$authA = @{ Authorization = '' }
$authB = @{ Authorization = '' }

# 1. 注册
$r = Req 'POST' '/auth/register' @{ email = $emailA; password = $password; display_name = 'Check A'; locale = 'en' }
Expect '注册新账号' $r.code 201 ''
$userAId = $r.body.user.id
$tokenA = $r.body.tokens.access_token
$refreshA = $r.body.tokens.refresh_token
$authA.Authorization = "Bearer $tokenA"

# 2. 重复邮箱
$r = Req 'POST' '/auth/register' @{ email = $emailA; password = $password; display_name = 'Check A2'; locale = 'en' }
Expect '重复邮箱' $r.code 409 ''
Expect '重复邮箱错误码' (ErrCode $r) 'AUTH_EMAIL_TAKEN' ''

# 3. 弱密码
$r = Req 'POST' '/auth/register' @{ email = "check-weak-$suffix@example.com"; password = '123'; display_name = 'W'; locale = 'en' }
Expect '弱密码' $r.code 422 ''

# 4. 错误密码
$r = Req 'POST' '/auth/login' @{ email = $emailA; password = 'wrong-password' }
Expect '错误密码' $r.code 401 ''
Expect '错误密码错误码' (ErrCode $r) 'AUTH_INVALID_CREDENTIALS' ''

# 5. 无令牌
$r = Req 'GET' '/auth/me' $null $null
Expect '无令牌访问 /auth/me' $r.code 401 ''

# 6. 建团队
$r = Req 'POST' '/teams' @{ name = "Check Team $suffix" } $authA
Expect '创建团队' $r.code 201 ''
$teamId = $r.body.id

# 7. /me 的当前团队与角色
$r = Req 'GET' '/auth/me' $null $authA
Expect '/auth/me 团队数' (@($r.body.teams).Count) 1 ''
Expect '/auth/me 角色' ([string]$r.body.teams[0].role) 'owner' ''

# 8. 跨团队隔离：B 读 A 的团队必须 404
$r = Req 'POST' '/auth/register' @{ email = $emailB; password = $password; display_name = 'Check B'; locale = 'en' }
Expect '注册第二个账号' $r.code 201 ''
$authB.Authorization = "Bearer $($r.body.tokens.access_token)"

$r = Req 'GET' "/teams/$teamId" $null $authB
Expect '跨团队读取' $r.code 404 ''
$r = Req 'GET' "/teams/$teamId" $null @{ Authorization = $authB.Authorization; 'X-Team-Id' = $teamId }
Expect '跨团队 X-Team-Id' $r.code 404 ''

# 9. 加入后权限不足
$r = Req 'POST' "/teams/$teamId/members" @{ email = $emailB; role = 'member' } $authA
Expect '添加成员' $r.code 201 ''
$r = Req 'POST' "/teams/$teamId/members" @{ email = $emailA; role = 'member' } $authB
Expect '成员越权添加' $r.code 403 ''
Expect '成员越权错误码' (ErrCode $r) 'TEAM_ROLE_INSUFFICIENT' ''

# 10. 最后一名 owner 不可降级
$r = Req 'PATCH' "/teams/$teamId/members/$userAId" @{ role = 'admin' } $authA
Expect '降级唯一 owner' $r.code 403 ''
Expect '降级唯一 owner 错误码' (ErrCode $r) 'TEAM_ROLE_INSUFFICIENT' ''

# 11. refresh 轮换 + 重放
$r = Req 'POST' '/auth/refresh' @{ refresh_token = $refreshA }
Expect 'refresh 轮换' $r.code 200 ''
$refreshA2 = $r.body.refresh_token
$r = Req 'POST' '/auth/refresh' @{ refresh_token = $refreshA }
Expect '旧 refresh 重放' $r.code 401 ''
$r = Req 'POST' '/auth/refresh' @{ refresh_token = $refreshA2 }
Expect '复用后同链 refresh' $r.code 401 ''

# 12. 登出
$r = Req 'POST' '/auth/logout' @{ refresh_token = $refreshA2 } $authA
Expect '登出' $r.code 204 ''

# 13. 连续失败 → 429 + Retry-After
$lockEmail = "check-lock-$suffix@example.com"
$r = Req 'POST' '/auth/register' @{ email = $lockEmail; password = $password; display_name = 'Lock'; locale = 'en' }
$limited = $null
for ($i = 0; $i -lt 11; $i++) {
    $limited = Req 'POST' '/auth/login' @{ email = $lockEmail; password = 'wrong-password' }
    if ($limited.code -eq 429) { break }
}
Expect '连续失败触发 429' $limited.code 429 ''
if ($limited.headers -notmatch 'Retry-After:\s*\d+') { Fail '429 响应缺少 Retry-After 头' }

Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue

if ($script:failures.Count -gt 0) {
    Write-Host "认证自检失败 $($script:failures.Count) 项：" -ForegroundColor Red
    $script:failures | ForEach-Object { Write-Host " - $_" -ForegroundColor Red }
    exit 1
}
Write-Host "认证与权限自检通过：注册/登录/刷新轮换/复用检测/团队隔离/RBAC/限流" -ForegroundColor Green
exit 0
