# Day 27 交接：异常恢复与备份

## 交付

| 能力 | 实现 | 验证 |
|---|---|---|
| 任务图中断恢复 | `graph_runner.recover()`（已有） | 全量自检/单模块 |
| 开发运行恢复 + 重试 | `DEV_RUN_INTERRUPTED`、`POST /dev-runs/{id}/retry` | check-day27 |
| 生产运行恢复 | `PRODUCTION_INTERRUPTED` | check-day27 |
| 部署中断恢复 | `DEPLOY_INTERRUPTED`（pending/deploying） | check-day27 |
| 容器异常自动重启 | `runtime_service.should_auto_restart` + builder `/containers/restart`，300s 冷却 | check-day27 强停容器后自动 running |
| 汇总补算 | `POST /analytics/backfill`；启动补算最近 2 天 | check-day27 + 单测 |
| 数据库备份 | `scripts/backup-db.ps1`（pg_dump -Fc + pg_restore -l + 保留 7 份） | check-day27 |
| 前端补算入口 | 运营看板 owner/admin 显示“补算最近 7 天” | 构建/三语 |

## 关键实现

- `backend/app/main.py`：lifespan 按 graph → dev → production → deploy 顺序恢复，再补算汇总；
  单个失败只记日志。
- `backend/app/core/config.py`：`recovery_on_startup_enabled`、`analytics_startup_backfill_days`；
  备份份数由 `scripts/backup-db.ps1 -Keep` 控制（默认 7）。
- `backend/app/modules/m03_agents/repo/dev_repo.py`、`m12_production/repo/production_repo.py`、`m08_release/repo/deploy_repo.py`：批量 update，不加载对象。
- `backend/app/modules/m09_runtime/service/runtime_service.py:94`：`should_auto_restart(...)` 纯函数，便于测试。
- `backend/app/modules/m11_analytics/service/analytics_service.py`：`backfill_window`、`backfill`、`backfill_missed`。
- `backend/app/modules/m03_agents/service/dev_service.py`：`retry_dev_run` 复用 `create_dev_run`，新建记录。
- `backend/app/modules/m01_users/...` 未改；恢复不需要用户权限。

## 实测

- `scripts/check-day27.ps1` 通过：三类 running 记录重启后分别变为
  `DEV_RUN_INTERRUPTED` / `PRODUCTION_INTERRUPTED` / `DEPLOY_INTERRUPTED`；运行中步骤同步失败，
  生产运行未开始的步骤标为 `skipped`；
  `POST /analytics/backfill` 返回 200；备份约 2.38 MB 且 `pg_restore -l` 通过；
  容器被 `docker stop` 后约 30–60s 自动 running。
- `scripts/test.ps1` = 176 passed（含 `tests/test_day27_recovery.py`）。
- `alembic current` = 0024（Day 27 无新迁移）。
- 全量 `scripts/check.ps1` 30 步见提交记录。

## 已知问题

1. **不自动续跑**：中断只会被标记失败，重试要用户点；避免重复计费与重复副作用。
2. **恢复是进程级**：多 worker 部署时每个 worker 启动都会执行一次 update；当前单进程 compose，
   若水平扩展需要改成 leader 选举或数据库 advisory lock。
3. **备份不自动调度**：脚本需外挂 cron/计划任务；未做 WAL/PITR。
4. **自动重启冷却 300s**：崩溃循环时最多每 5 分钟尝试一次；容器持续 crash 需要人工看日志。
5. **生产重试仍是整条**：不按 stage 断点续跑（Day19 的既有边界）。
6. **补算按天全量**：区间大时耗时长；`POST /analytics/backfill` 上限 90 天。

## 下一步（Day 28）

发布流程：Release、版本号、Git tag、升级说明、回滚；或按 ROADMAP 顺序继续。
