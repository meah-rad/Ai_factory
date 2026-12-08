# ADR-042：进程重启恢复、容器自动重启与数据库备份

- 状态：已接受（Day 27）
- 日期：2026-12-08
- 相关：ADR-033（后台任务）、ADR-034（部署失败恢复）、ADR-040（开发运行）、ADR-041（安全）

## 背景

平台用单进程 asyncio 跑开发、生产、任务图、部署与运行采样。进程一旦在运行中间退出（容器重建、
OOM、手动重启），数据库里会留下 `pending/running` 的记录：前端永远转圈，用户既不能重试也不能取消。
已部署的应用容器如果被外部 `docker stop`，运行采样器只报告异常，不会把它拉回来。
M11 的 `rollup_daily` / `score_apps` 在停机期间漏跑后没有补算入口。数据库也只有人工 `pg_dump`。

Day 27 要让这些状态可恢复、可重试、可补算，并且备份可验证。

## 决策

### 1. 启动时统一标记中断，不自动续跑

`app.main` 的 lifespan 在 `recovery_on_startup_enabled=True` 时依次调用：

- `graph_runner.recover()`：任务图 `running/paused/pending` → failed，`GRAPH_INTERRUPTED`（已有）
- `dev_runner.recover()`：开发运行与运行中步骤 → failed，`DEV_RUN_INTERRUPTED`
- `production_service.recover()`：生产运行 → failed；运行中步骤 → failed、未开始步骤 → skipped，`PRODUCTION_INTERRUPTED`
- `deploy_service.recover_interrupted()`：`pending/deploying` 部署 → failed，`DEPLOY_INTERRUPTED`

**只标记，不自动重跑**：自动续跑会在计费与副作用上产生第二次执行，用户应显式重试。
单个模块恢复失败只记 `logger.exception`，不阻止服务启动。

### 2. 重试是新建记录，不原地改历史

`POST /dev-runs/{run_id}/retry` 复制原运行的 requirement、agent 快照、max_fix_rounds 与
incremental 标记，走 `create_dev_run` 新建一条运行。生产运行已有 `POST /production-runs/{id}/retry`。
这样历史记录（tokens、步骤、错误）不会被覆盖，可审计。

### 3. 容器异常自动拉起

运行采样器每轮先 inspect 每个 deployed 容器；`should_auto_restart` 只在
「deployment=deployed、容器存在、状态不是 running/restarting/created/paused、距上次尝试 ≥300s」
时返回 True，然后调用 builder 的 `/containers/restart`。冷却时间防止崩溃循环打爆 builder。
`stopped` 是用户主动停止，不自动拉起。

### 4. 汇总补算双入口

- `POST /analytics/backfill {days}`：`team:manage`，按天重跑 `rollup_daily`（内含 `score_apps`），返回行数。
- 启动时 `analytics_service.backfill_missed(settings.analytics_startup_backfill_days)`（默认 2 天）：
  覆盖停机窗口，不需要用户操作。

`rollup_day` 本身按天 upsert，重复补算是幂等的。

### 5. 数据库备份用 custom-format dump 并验证

`scripts/backup-db.ps1`：

1. `docker exec aif-postgres pg_dump -Fc -f /tmp/<name>`；
2. `pg_restore -l` 校验归档头；
3. `docker cp` 到 `backups/`；
4. 大小 <1 KiB 视为失败；默认保留最近 7 份。

`backups/` 已在 `.gitignore`，不进仓库。恢复命令写在脚本注释里：
`pg_restore --clean --if-exists`。备份不自动上传，生产环境应挂到宿主外部存储/定时任务。

## 后果

- 重启后不再有永久 `running` 记录；用户看到 `*_INTERRUPTED` 并可重试。
- 自动重启有 5 分钟冷却，最坏情况容器在采样间隔（30s）后恢复。
- 补算按天全量重算，最近 2 天成本可接受；更长区间由用户显式触发。
- 备份是逻辑备份，恢复需要同版本 PostgreSQL；未做 PITR/WAL 归档。
- 中断码属于运行级错误码，不对外暴露为 HTTP 错误；HTTP 仍是原有 404/409/422。
