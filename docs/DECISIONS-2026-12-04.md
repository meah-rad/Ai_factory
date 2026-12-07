# 决策记录：回滚、开发版策略、资源限制、清理与模型切换

> 日期：2026-12-04（Day 17 之后）
> 状态：**已拍板，本轮不开发**。下一窗口按第 6 节的顺序执行。
> 相关文档：`docs/HANDOFF-Day17.md`、`ROADMAP.md`、`MODULES.md`、`docs/architecture/ADR-031-build-system.md`、`ADR-032-app-deployment.md`。

## 1. 部署回滚（必做）

**决策**：部署必须支持回滚，回滚也是一次「向前」的部署记录，不修改历史。

**接口**：`POST /deployments/{deployment_id}/rollback`

- 权限 `project:write`，团队隔离，跨团队返回 404。
- 只接受本项目、状态为 `deployed` / `stopped` / `failed` 的历史部署（`failed` 仅在镜像仍存在时允许）。
- 目标部署的 `image_ref` 必须仍在本机（builder `docker image inspect` 校验），否则 422 `DEPLOY_IMAGE_MISSING`。
- 行为：以目标部署的 `image_ref` 创建一条**新** Deployment（`revision = 当前最大 + 1`），
  复用项目现有的 `DeployTarget`，走与普通部署相同的「停旧容器 → 起新容器 → 写 Traefik 路由」链路。
- 数据：`m08_deployments` 增加可空列 `rolled_back_from UUID REFERENCES m08_deployments(id) ON DELETE SET NULL`，
  迁移 `0017_add_deployment_rollback.py`；不引入新的状态值。
- 前端：部署历史每行加「回滚到此版本」按钮（仅历史版本显示），成功后跳转到新部署详情。

**验收**：部署 v1 → 部署 v2（页面内容不同）→ 回滚到 v1 → 新 revision 记录 `rolled_back_from=v1`，
直连端口与 Traefik 域名都返回 v1 内容，旧 v2 容器已停止，历史记录完整可追溯。

## 2. 版本策略（Day 30 前统一开发版）

**决策**：Day 30 之前不区分开发版/发布版，不引入 Release、Git tag、灰度等概念。

- 所有构建与部署都视为开发版；`commit_sha` 继续保留，仅用于回溯，不做发布语义。
- 不实现 `m08_releases`，不新增 `channel` 字段，不做「发布」页面。
- Day 30 之后再补：`channel`（dev/release）、Git tag、发布记录、版本对比；届时用迁移加列，不破坏现有数据。

## 3. 容器资源限制（设备能力的 85%）

**实测容量**（同一台开发机）：

| 视角 | CPU | 内存 |
|---|---|---|
| Docker Desktop VM（容器实际可用） | 12 | 28,736,000,000 B ≈ 26.76 GiB |
| Windows 宿主机 | 16 | 34,050,998,272 B ≈ 31.71 GiB |

**决策**：应用容器按 Docker VM 的 85% 做硬上限，剩余 15% 留给平台（postgres/redis/backend/frontend/builder/traefik/sandbox）。

- 单容器：`--memory=23296m`（≈22.75 GiB，85%）、`--memory-swap=23296m`（禁止额外 swap）、`--cpus=10`（85% × 12）、`--pids-limit=512`。
- 由 builder 的 `/containers/run` 统一注入，项目无法绕过；环境变量可覆盖（`DEPLOY_MEMORY_LIMIT`、`DEPLOY_CPU_LIMIT`），便于换机。
- 平台容器另加 compose `deploy.resources.limits`，预留总量控制在 15% 内（建议 builder 2 CPU/4 GiB、sandbox 4 CPU/8 GiB，实施时按实测调整）。
- 说明：Docker 无法对「一组容器」做总量配额，V1 采用「单容器 85% 硬上限 + 同时只允许少量应用」；
  若后续并发应用增多，再引入「应用总配额 85% + 单容器分配」的调度器。

## 4. 容器、路由与镜像保留策略

**决策**：可复用的保留，不可复用的清理，镜像尽量保存。

- 部署成功后：停掉并**删除**上一版应用容器（`docker rm -f`），删除它的 Traefik 路由文件（`.yml` 与 `.yml.off`）。
- 部署失败时：不动正在运行的旧容器；删除本次创建的半成品容器，保留日志。
- 路由目录：只保留当前运行版本的路由；历史版本的路由文件删除（镜像在，随时可重新部署/回滚）。
- 镜像：**不自动 prune**。`aifactory/apps/*` 全部保留；仅在磁盘使用率超过 80% 时提示人工清理，
  优先删除超过 30 天且未被任何部署记录引用的镜像。
- 巡检：每日一次孤儿清理——`aif-app-*` 容器中不属于任何 `deployed` 记录的删除；无容器的路由文件删除。
- 本轮已手工清理：10 个 `.yml.off` 路由、重复的 `aifactory/builder:test` 镜像、5 个根目录临时日志；
  其他项目的停止容器（imagevault/sigan/planning 等）**未动**，避免误删。

## 5. 模型切换

**原决策（2026-12-04）**：取消 `glm-5.3-flash`，默认模型改为 `Qwen3.8-27B-AWQ`。

- Provider 的 `models` 列表与默认选型改为 `Qwen3.8-27B-AWQ`；`glm-5.3-flash` 从候选中移除。
- 自检脚本（`check-agents.ps1`、`check-graph.ps1`、`check-day12.ps1` 等）的选型从 `glm*` 改为该模型。
- 切换后重新标定各角色 `max_tokens`（Qwen 是否推理模型需实测）：planner 2000、architect 4000、coder 6000、tester 3000 作为初始值，跑通后回写脚本。
- 本轮只记录决策，不改代码/配置，避免在未验证网关可用性的情况下打断现有自检。

**2026-12-07 修订**：门户已授权 `deepseek-flash`，而 Qwen 仍未出现在 `/models`。默认模型
改为 Loctek `deepseek-flash`；`glm-5.3-flash` 保留为回退条目（`Loctek-GLM`），不删除。
脚本选型从 `glm*` 改为 `deepseek*`，预算按实测回写；结果见 §8。

## 6. 下一窗口执行顺序

1. **回滚**：迁移 0017 + service/API + 前端按钮 + `check-day17` 增补或新 `check-day18`。
2. **资源限制**：builder `docker run` 注入 85% 上限；compose 平台限额；部署后 `docker inspect` 断言。
3. **清理策略**：部署成功删旧容器/路由；每日孤儿巡检；镜像保留与磁盘告警。
4. **模型切换**：先探测 `Qwen3.8-27B-AWQ` 可用性与耗时，再改 provider 与脚本预算，跑 `check-agents`/`check-graph` 验证。（2026-12-07 已由 §8 的 `deepseek-flash` 方案取代。）
5. 以上通过后再做 Day 19 端到端流水线（需求进、可访问应用出）。

> 明确：本轮（2026-12-04 这次对话）不开始上述开发，只落决策与清理。

## 7. Day 18 执行结果（2026-12-05）

- 第 1–3、5 项已完成：迁移 0017 + 回滚 API/前端/三语、builder 资源注入 + compose 限额、
  成功后清理 + 每日巡检、`tests/test_deploy_rollback.py`、`scripts/check-day18.ps1`；
  详见 `docs/HANDOFF-Day18.md` 与 `docs/architecture/ADR-034-deploy-rollback-and-resource-limits.md`。
- 第 4 项（模型切换）于 **2026-12-07 完成**：门户授权 `deepseek-flash` 后切换并实测（见 §8）。
  Qwen3.8-27B-AWQ 始终未出现在 `/models`，调用仍 403，因此未采用。

## 8. Day 18 模型切换结果（2026-12-07）

- `/models` 现返回 `deepseek-flash`、`glm-5.3-flash`；Qwen 各命名变体仍 403。
- 默认 provider 改为 `deepseek-flash`，`glm-5.3-flash` 保留为 `Loctek-GLM` 回退条目。
- `deepseek-flash` 是推理模型（`reasoning_content` 非空），支持 JSON Schema；实测 ping 约
  2.0s，结构化输出 275 tokens / 3.3s。
- 脚本选型统一改为 `deepseek*`，预算回写为 planner 2000 / architect 4000 / coder 6000 /
  tester 3000；`check-skills` 用 800、`check-tools` 用 1200。
- 验证：`check-agents` 通过（971 tokens / 5.0s）、`check-graph` 通过（9237 tokens）、
  `check-day12` 通过（45007 tokens、`test_exit=0`）、`check-skills` 通过（194 tokens）、
  `check-tools` 通过（2981 tokens）。`check-pipeline.ps1` 调用的 `/pipelines/*` 路由已不存在
  （早于本次改动的脚本腐化），不在 `check.ps1` 的 22 步内。
