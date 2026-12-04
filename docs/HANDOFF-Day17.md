# 交接说明：Day 17 结束时的状态与待办

> 用途：新窗口/新同学接手时先读这一页，再读 `ARCHITECTURE.md`、`ROADMAP.md`、`MODULES.md`。
> 生成时间：2026-12-04；对应提交：`f041b40 docs: add Day 17 handoff and known-issues list`。
> 已拍板的五项决策见 `docs/DECISIONS-2026-12-04.md`（回滚、开发版策略、85% 资源限制、清理策略、模型切换）。

## 1. 现在能跑什么

- 7 个容器：`postgres / redis / sandbox / backend / frontend / builder / traefik`，全部 healthy。
- 全量自检：`powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1`
  —— 21 步，包含真实模型调用、真实镜像构建、真实容器部署与 Traefik 访问。
- 单元测试：`scripts\test.ps1` —— 91 passed（纯函数与契约，连接数据库的集成测试尚未做）。
- 分层契约：`lint-imports --config backend/.importlinter` —— 23 kept / 0 broken。
- 数据库迁移：`alembic current` = `0016 (head)`，`alembic check` 无漂移。
- 前端页面：项目详情可进入 开发（develop）→ 测试（tests）→ 构建（builds）→ 部署（deploy）
  → 运行监控（runtime）→ 使用分析（usage），团队级 `/analytics`。

一句话能力：**输入需求 → 四角色 Agent 写代码 → 平台跑测试并自动修 → 构建镜像 → 部署容器
→ 通过 Traefik 访问 → 采集运行与使用数据**，全链路已能真实跑通。

## 2. 模块与 ADR 对应

| 模块 | 状态 | 关键决策 |
|---|---|---|
| M01 认证/团队/语言 | 完成 | 语言注册表 + `*_i18n`（ADR-015） |
| M02 项目/需求 | 完成 | 需求只追加，project_configs |
| M03 Agent / DAG / 开发流水线 / 功能点 | 完成 | 工具调用（ADR-027）、固定四角色（ADR-028） |
| M04 模型接入 | 完成 | 多家 provider、resolve_ips |
| M05 Skill 中心 | 完成 | 版本不可变 + 注入预算（ADR-025） |
| M06 工作区/沙箱 | 完成 | 路径防护、命令白名单 |
| M07 测试中心 | 完成 | 运行即事实、用例派生（ADR-030） |
| M08 构建/部署 | 完成 | builder 唯一持有 socket（ADR-031）、部署 file provider（ADR-032） |
| M09 运行中心 | 完成 | 30s 采样，backend 只读状态（ADR-033） |
| M10 模板/市场 | **未开始** | Day 22–23 |
| M11 使用分析 | 基础完成 | access.log 增量 + asyncio 周期任务（ADR-033） |

部署相关的环境约束：内网使用、自签证书、域名内网自建（ADR-026）；测试阶段继续用现有
模型，正式由用户自配、额度不限（需求方口径）。

## 3. 已知问题（按优先级）

### P0：影响「能不能交付」的问题

1. **没有回滚**：部署只能向前，`m08_deployments` 已有 `revision` 与历史，但没有 rollback
   接口。**已拍板：必做，Day 18 第一项**（新记录 + `rolled_back_from`，见决策文档第 1 节）。
2. **没有 Release / Git tag 概念**：构建的 `commit_sha` 取自沙箱，未打 tag。**已拍板：Day 30
   前不区分开发版/发布版**，不实现 Release，只保留 `commit_sha` 回溯；Day 30 后再加 `channel`。
3. **端到端仍分步操作**：需求 → 开发 → 测试 → 构建 → 部署没有一条命令/一个页面串起来；
   Day 19。
4. **应用容器无资源限制**：`docker run` 未加 `--memory/--cpus`。**已拍板：按 Docker VM 的 85%
   限制**（单容器 22.75 GiB / 10 CPU，见决策文档第 3 节）。
5. **旧容器与路由文件堆积**：每次重新部署会停旧容器但不删除。**已拍板：部署成功即删旧容器与
   旧路由；镜像保留，孤儿每日巡检**（见决策文档第 4 节）。
6. **模型网关不稳定**：`glm-5.3-flash` 是推理模型，长输出会被网关 504 或截断。**已拍板：取消
   `glm-5.3-flash`，改用 `Qwen3.8-27B-AWQ`**，并重新标定 `max_tokens`（决策文档第 5 节）。
7. **内网镜像源 403**：`docker.nju.edu.cn` 对 `docker:27-cli`、部分基础镜像返回 403；
   重建 builder 必须 `docker build --pull=false`。需要把 builder 基础镜像固化到本地仓库，
   或在 Dockerfile 里用本地 tag。

### P1：上线前应补的工程与安全问题

1. **Token 存 localStorage**：XSS 可窃取；建议 httpOnly + SameSite Cookie 或短期内存 token。
2. **`/api/v1/docs`、`/openapi.json` 默认公开**：生产应关闭或加权限。
3. **错误文案只有中文**：错误码有词典，但后端 message 未按 `Accept-Language` 本地化。
4. **无限流、无 `/metrics`**：登录、Agent 运行、构建/部署都可能被刷；Day 21 计划
   Prometheus 指标。
5. **CI 只跑 pytest + import-linter + 前端 build**：没有 docker compose 冒烟，也没有
   Playwright；E2E 只在本地 PowerShell 脚本里。
6. **无数据库集成测试**：91 条测试都是纯函数；repo/service 的 SQL、事务、团队隔离靠
   `check-*.ps1` 兜底。
7. **进程内后台任务**：采样、采集、开发流水线、测试运行都是 asyncio 任务；多副本部署会
   重复执行。上多副本前必须加分布式锁或改用 worker（ADR-033 已留迁移路径）。
8. **备份只有手动脚本**：`scripts/backup.ps1` 未进计划任务，也没有恢复演练记录。
9. **日志无轮转**：backend/builder 用 Docker 默认 json-file，长期运行会占满磁盘。

### P2：体验与架构债

1. 前端页面多为单文件大组件（Agent 页约 600 行），无组件测试、无 lint 脚本。
2. 列表分页不统一：除项目列表外，Skills/Agents/构建/部署都是 `limit` 截断，无游标。
3. 使用分析的 UV 是 IP 哈希近似；精确 UV 依赖模板阶段的 `aif_sid`。
4. 采样精度 30 秒；评分权重仍写死，未做成项目配置。
5. `docs/database/`、`docs/api/`、`docs/security/` 仍偏空，部分内容只在 ADR 与
   `MODULES.md`。
6. 越南语未做人工校验（需求方已确认不需要）。
7. 生成的应用没有统一的三语脚手架与访问标识，Day 22 模板会补。

## 4. 建议的下一段工作

> 2026-12-04 需求方已拍板：本轮只定决策不开发，下一窗口按 `docs/DECISIONS-2026-12-04.md` 第 6 节执行。

1. **部署回滚**：迁移 0017（`rolled_back_from`）+ `POST /deployments/{id}/rollback` + 前端按钮；
   验收：v1 → v2 → 回滚 → 新 revision 返回 v1 内容。
2. **资源限制**：builder 注入 85% 上限（`--memory=23296m --cpus=10 --pids-limit=512`），
   compose 平台侧限额；部署后 `docker inspect` 断言。
3. **清理策略**：部署成功删旧容器与旧路由，镜像保留；每日孤儿巡检与磁盘告警。
4. **模型切换**：先探测 `Qwen3.8-27B-AWQ` 可用性与耗时，再改 provider、脚本选型与预算，
   跑 `check-agents`/`check-graph` 验证。
5. **Day 19 端到端流水线**：一条接口/页面串起 需求 → 开发 → 测试 → 构建 → 部署，失败可重试；
   验收：一条需求产出可访问应用。
6. **交付前加固**：文档端点收紧、登录限流、备份定时、CI 增加 compose 冒烟。
7. **测试补强**：至少给 repo 层加事务型集成测试（pytest + 测试库），把 21 步脚本里最贵的
   两步（真实模型/真实构建）做成可选。

## 5. 常用命令

```powershell
cd C:\Log\AIfarch

# 启停
docker compose up -d --build
docker compose ps

# 全量自检（21 步，约 6–12 分钟，含真实模型/构建/部署）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1

# 单日自检
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day17.ps1

# 单元测试 / 契约
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test.ps1
docker compose exec -T backend lint-imports --config backend/.importlinter

# 迁移
docker compose exec -T backend alembic current
docker compose exec -T backend alembic check

# 备份 / 清理开发数据
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\reset-dev.ps1 -PruneTestData -Yes
```

## 6. 新窗口接手时的第一条检查

```powershell
cd C:\Log\AIfarch
git log --oneline -3          # 应看到 f041b40
docker compose ps             # 应看到 7 个 healthy
docker compose exec -T backend alembic current   # 0016 (head)
```

若 `.env` 缺失，先按 `.env.example` 生成，并确认 `BUILDER_TOKEN` 已设置。
