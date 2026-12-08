# Day 28: copy-truncate 轮转 Traefik access.log。
# Traefik 本身不做日志轮转；文件在命名卷里，backend 只读挂载。
# Linux 下用 cron / systemd timer，Windows 下用任务计划程序，建议每天一次。
param(
    [int]$Keep = 3,
    [string]$Container = 'aif-traefik'
)

$ErrorActionPreference = 'Stop'
if ($Keep -lt 1 -or $Keep -gt 30) { throw 'Keep 必须在 1..30' }

$before = & docker exec $Container sh -c 'wc -c < /var/log/traefik/access.log'
if ($LASTEXITCODE -ne 0) { throw "读取 access.log 失败（容器 $Container）" }

$inner = @"
set -eu
f=/var/log/traefik/access.log
[ -f "`$f" ] || exit 0
ts=`$(date -u +%Y%m%d-%H%M%S)
if [ -s "`$f" ]; then
  cp "`$f" "/var/log/traefik/access-$ts.log"
fi
: > "`$f"
ls -1t /var/log/traefik/access-*.log 2>/dev/null | tail -n +$($Keep + 1) | xargs -r rm -f
"@

& docker exec $Container sh -c $inner
if ($LASTEXITCODE -ne 0) { throw '轮转命令失败' }

$after = & docker exec $Container sh -c 'wc -c < /var/log/traefik/access.log'
$archives = & docker exec $Container sh -c 'ls -1 /var/log/traefik/access-*.log 2>/dev/null | wc -l'
Write-Host "access.log: $($before.Trim()) -> $($after.Trim()) bytes, archives=$($archives.Trim()) (keep=$Keep)"
if ([int64]$after.Trim() -ne 0) { throw "轮转后 access.log 应为空，实际 $($after.Trim())" }
if ([int]$archives.Trim() -gt $Keep) { throw "归档数量 $($archives.Trim()) 超过 Keep=$Keep" }
