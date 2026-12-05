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
| 模型切换 | **阻塞** | 两个凭据均无 `Qwen3.8-27B-AWQ` 权限（403），按决策先探测后切换，本轮不改选型 |

## 3. 已知问题（按优先级）

1. **模型仍是 `glm-5.3-flash`**：长输出仍可能被网关 504 或 `max_tokens` 截断。需要一把
   有 `Qwen3.8-27B-AWQ` 权限的 Base URL + API Key，再用 planner 2000 / architect 4000 /
   coder 6000 / tester 3000 实测回写脚本（`check-agents.ps1`、`check-graph.ps1`、
   `check-day12.ps1` 等的 `glm*` 选型）。
   2026-12-05 复核补充：`itsub1.loctek.com/v1` 返回 401、`ai-hubs.loctek.com/dsh-gateway`
   返回 401/404，本机无 vLLM/Ollama 端口，数据库 `m04_providers` 为 0 行；即当前环境
   不存在第二把可用凭据或本地模型服务，必须由外部提供。
2. **Release / Git tag / 开发版 vs 发布版未做**：按决策推迟到 Day 30 前，不建 `m08_releases` 表。
3. **回滚到 `failed` 版本依赖本机镜像**：镜像被清理时返回 422 `DEPLOY_IMAGE_MISSING`；
   这是有意的，避免“回滚成功但容器起不来”。
4. **巡检会删除已停止版本的容器**：keep 清单只含 `deployed/pending/deploying`，所以
   `stopped` 记录在次日巡检后无法 `start`，只能回滚重建；这是「旧版本不长期占资源」的取舍。
5. **验收脚本会留下测试团队/项目/镜像**：与 `check-day16/17` 一致，未自动清理数据库记录；
   容器与路由在脚本末尾会删掉。

## 4. 下一窗口（Day 19）

先解决模型权限，然后做完整生产流水线：需求 → PRD → 任务 → 开发 → 测试 → 构建 → 发布 → 运行，
验收一次无需人工写代码的端到端小软件生产（`docs/DECISIONS-2026-12-04.md` §6 第 5 条）。

建议顺序：

1. 配好 Qwen 凭据并用 `scripts/check-agents.ps1`、`scripts/check-graph.ps1` 验证可用性与耗时；
   回写各角色 `max_tokens`。
2. 跑 `scripts/check.ps1` 全 22 步，确认 Day 18 改动没有回归。
3. 再开始 Day 19 的端到端脚本与页面。

## 5. 常用命令

```powershell
docker compose ps
docker compose exec -T backend alembic current
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day18.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
```
