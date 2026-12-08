# Day 28 交接：性能、日志容量与访问数据保留

## 交付

| 项 | 内容 | 证据 |
|---|---|---|
| 小并发压测 | `scripts/bench_day28.py`（纯标准库，api/hosts 两种模式） | API 120 请求/6 并发，APPS 24 请求/4 并发 |
| 复用镜像 | 已有 `aifactory/apps/*` 镜像打唯一 tag + 构建记录，不重新构建 | 两个容器均来自已有镜像层 |
| 日志轮转 | `scripts/rotate-traefik-log.ps1`，copy-truncate，保留 3 份 | `24510 -> 0 bytes, archives=1` |
| 日志指标 | access.log 字节/存在/告警 + 解析/失败/未匹配行数 | `aif_traefik_*` |
| 保留清理 | `POST /analytics/retention`，默认 30 天，owner/admin | 90 天前事件删除，count=0 |
| 索引 | `ix_m02_projects_team_created` | 迁移 0025，alembic head |
| 验收 | `scripts/check-day28.ps1`，挂 `check.ps1` 第 28 步 | “Day28 自检通过” |

实测（本机）：API 120 req / 0 err / 68.86 rps / p95 116.9ms；APPS 24 req / 0 err / 64.95 rps / p95 71.5ms。

## 实现要点

- 压测脚本在 backend 容器运行，复用其 Python 与网络；宿主机不装依赖。
- `bench_day28.py hosts` 直接访问 `http://traefik/` 并带 Host 头，验证的是 edge 链路而不是端口直连。
- 日志轮转通过 `docker exec` 在 Traefik 容器内完成，不改 Compose 的日志驱动。
- 保留清理只删 `m11_visit_events`，不动 rollup 表；rollup 由 Day 27 的补算维护。
- 迁移 0025 只加索引，可在线执行。

## 已知问题

1. 未做表分区：当前用索引 + 显式清理，数据量再上一个量级时需要重新评估。
2. 日志轮转没有常驻定时器，需要运维在 cron/计划任务里调用脚本。
3. 压测结果是单机参考值，受模型与宿主机负载影响，不作为 SLA。
4. `check-day28.ps1` 会临时打 tag 复用镜像，失败时会留下 `d28-bench-*` tag（可用 `docker rmi` 清掉，不影响镜像层）。
5. 应用容器仍复用历史镜像内容，压测只验证链路与并发，不验证新构建产物。

## Day 29 建议

按 ROADMAP 做干净 Docker 主机部署与业务验收：从空主机按文档安装、初始化、建团队、配模型、建项目、生成并发布软件。
