# 交接说明：Day 18 结束时的状态与待办

> 用途：新窗口/新同学接手时先读这一页，再读 `ARCHITECTURE.md`、`ROADMAP.md`、`MODULES.md`。
> 生成时间：2026-12-05；对应提交：本批 Day 18 提交（含本文件）。
> Day 18 决策与代价见 `docs/architecture/ADR-034-deploy-rollback-and-resource-limits.md`。

## 1. 现在能跑什么

- 7 个容器：`postgres / redis / sandbox / backend / frontend / builder / traefik`，全部 healthy。
- 数据库迁移：`alembic current` = `0017 (head)`；`m08_deployments.rolled_back_from` 已落库。
- 全量自检：`scripts/check.ps1` 现为 **22 步**；新增第 22 步 `check-day18.ps1` 已单独跑通。
- 单元测试：`scripts/test.ps1` 为 **101 passed**（新增回滚资格、容器名、缺容器识别、
  `rolled_back_from` schema 断言）。
- 部署页：历史版本每行「回滚到此版本」，显示「回滚自 vN」，成功后跳到新部署详情。

一句话能力：**输入需求 → 四角色 Agent 写代码 → 测试 → 构建 → 部署 → 可访问 →
失败可回滚、旧版本自动清理、每日对账、容器有资源上限**。

## 2. Day 18 交付

| 项 | 状态 | 关键事实 |
|---|---|---|
| 回滚 | 完成 | 迁移 0017；`POST /deployments/{id}/rollback`；复用 target/端口，`revision=max+1`，`rolled_back_from` 指来源；走完整停旧→起新→写路由 |
| 资源上限 | 完成 | builder 固定注入 `--memory=23296m --memory-swap=23296m --cpus=10 --pids-limit=512`；可用 `DEPLOY_*` 覆盖；builder 平台限额 2 CPU/4 GiB |
| 旧版本清理 | 完成 | 成功后删旧容器与 `.yml/.yml.off`；失败删半成品并恢复旧容器；镜像不自动 prune |
| 每日巡检 | 完成 | `deploy-patrol` 默认 86400s、延迟 300s；按 `deployed/pending/deploying` keep 清单删孤儿容器与无主路由；磁盘 >80% 只告警 |
| 模型切换 | 完成（2026-12-07） | 门户授权 `deepseek-flash` 后切换：脚本选型 `glm*`→`deepseek*`，预算 planner 2000/architect 4000/coder 6000/tester 3000；`check-agents`/`check-graph`/`check-day12`/`check-skills`/`check-tools` 全部通过；Qwen 仍未在 `/models` 暴露 |

## 3. 已知问题（按优先级）

1. **模型已切到 `deepseek-flash`**：`glm-5.3-flash` 保留为 `Loctek-GLM` 回退条目；Qwen 仍
   未在 `/models` 暴露（调用 403），若后续开放可再评估。`deepseek-flash` 是推理模型，长输出仍
   可能被 `max_tokens` 截断；当前预算已由 `check-agents`/`check-graph`/`check-day12` 实测通过。
   `check-pipeline.ps1` 调用的 `/pipelines/*` 路由已不存在，是早于本次改动的脚本腐化，不在
   `check.ps1` 的 22 步内。
2. **Release / Git tag / 开发版 vs 发布版未做**：按决策推迟到 Day 30 前，不建 `m08_releases` 表。
3. **回滚到 `failed` 版本依赖本机镜像**：镜像被清理时返回 422 `DEPLOY_IMAGE_MISSING`；
   这是有意的，避免“回滚成功但容器起不来”。
4. **巡检会删除已停止版本的容器**：keep 清单只含 `deployed/pending/deploying`，所以
   `stopped` 记录在次日巡检后无法 `start`，只能回滚重建；这是「旧版本不长期占资源」的取舍。
5. **验收脚本会留下测试团队/项目/镜像**：与 `check-day16/17` 一致，未自动清理数据库记录；
   容器与路由在脚本末尾会删掉。

## 4. 下一窗口（Day 19）

先做完整生产流水线：需求 → PRD → 任务 → 开发 → 测试 → 构建 → 发布 → 运行，
验收一次无需人工写代码的端到端小软件生产（`docs/DECISIONS-2026-12-04.md` §6 第 5 条）。

建议顺序：

1. 跑 `scripts/check.ps1` 全 22 步，确认 Day 18 改动与模型切换没有回归。
2. 再开始 Day 19 的端到端脚本与页面。

## 5. 常用命令

```powershell
docker compose ps
docker compose exec -T backend alembic current
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day18.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
```
