> 历史记录：本文记录 Day 1–10 的阶段评审结果，旧端口、旧架构和待决策项仅用于理解当时背景。当前分支的启动与部署以 [docs/DEPLOYMENT.md](DEPLOYMENT.md) 和 [README.md](../README.md) 为准。

# Day 1–10 回顾与待决清单

> 时点：2026-12-04 · 代码 `f22c115` · 范围：Phase 1 全部 + Phase 2 前 5 天
> 结论先行：Day 10 按 ROADMAP 验收完成；但「Day 10 完成」≠「平台能开发软件」——
> 真正改代码的能力在 Day 11，端到端案例在 Day 12。当前最大的风险不在功能，在工程质量
> （0 单测 / 0 CI / 无远端仓库）与运维空白（无备份、无日志轮转、无监控）。

---

## 1. Day 10 完成度

| 交付项 | 状态 | 证据 |
|---|---|---|
| SKILL.md 规范解析、元数据、分类 | ✅ | front-matter 严格校验；9 个接口；`check-skills.ps1` 26 组断言 |
| 版本不可变、启用/禁用 | ✅ | `GET .../versions/1` 内容不随 v2 改变；semver/checksum 双唯一 |
| 绑定 Agent 并影响输出 | ✅ | 真实 glm 调用，输出含 `SKILL-OK`，`run.skills[0].injected=true` |
| 团队隔离 | ✅ | 跨团队 404；两团队可各自导入同名 slug |
| 全量回归 | ✅ | `check.ps1` 14 步退出码 0 |

已登记未做（不阻塞验收）：项目级绑定（`m05_project_skills`，Day 25）、Skill 间依赖、
内容安全扫描、语义化升版校验、Skill 删除/归档、列表分页。

**一个需要你知道的语义**：Agent 绑定的是 slug，不是版本号。Skill 发新版本后，**同一个
Agent 版本的运行行为会变**。运行记录里存了当次 checksum 快照可追溯，但不能复现旧行为。
见第 3 节 D6。

---

## 2. 平台现状快照

| 维度 | 现状 |
|---|---|
| 代码 | 后端 6 模块 / 20 张业务表 / 9 个迁移 / 72 个接口操作；前端 11 个页面 |
| AI 能力 | 2 家供应商（A6API、Loctek）；4 个内置 Agent；DAG 编排（并行/暂停恢复/重试） |
| 多语言 | 管理界面 zh-CN/en/vi 共 415 key，三份词典 key 完全一致 |
| 文档 | 11 篇 ADR + 架构/接口/模块/路线图/变更日志/README |
| 自检 | 14 步 PowerShell 端到端脚本，含真实模型调用，全绿约 5–10 分钟 |
| 工程质量 | pytest 0 个；CI 无；git 远端无；tag 无；ruff/eslint 配置无 |
| 运维 | 无备份脚本、无日志轮转/上限、无 /metrics、无告警 |
| 开发库 | 247 用户 / 203 团队 / 141 条计费记录，全部是自检脚本产生的测试数据 |
| 部署 | 五容器 healthy；无 Traefik、无 HTTPS、无域名；`BASE_DOMAIN=apps.localhost` |

---

## 3. 需要你拍板的事（阻塞或影响后续节奏）

### D1. 代码托管与备份（最高优先）
- **现状**：`git remote` 为空，只有本机仓库；没有 tag。硬盘挂掉 = 10 天工作归零。
- **需要你给**：远端仓库地址（GitHub/Gitee/自建，私有即可），以及是否允许我把代码推上去。
- **建议**：今天先加 `scripts/backup.ps1`（`pg_dump` + 仓库打包到 `backups/`，保留 7 份），
  远端确定后再接每日推送。

### D2. 模型与预算
- **现状**：Loctek `glm-5.3-flash` 单次 25–65 秒，长输出会被 `max_tokens` 截断（Day 10 已遇到
  一次结构化输出失败）；A6API 把 18 字提示计成 3468 token，计量口径可疑。
- **需要你决定**：① Day 12 端到端用哪家、用哪个模型；② 每日 token 预算上限；
  ③ 是否需要我再接一个更快的模型（如 DeepSeek 官方 / 通义）做 Coder 专用。
- **建议**：Coder 用快模型，Planner/Tester 用稳模型；给每个团队加 token 配额（当前只有全局
  `AGENT_MAX_TOKENS`，没有按团队限流，存在被刷风险）。

### D3. 测试与 CI 是否现在补
- **现状**：`tests/` 只有 README，`requirements.txt` 没有 pytest；没有 `.github`。
  所有质量保障都压在那 14 个 PowerShell 脚本上——它们依赖真实模型、慢、且会抖动。
- **需要你决定**：是否允许我花 0.5–1 天在 Day 11 前补「pytest 最小集 + GitHub Actions」。
- **建议**：补。Day 11 的工具调用会真正写文件、执行命令，是最需要回归测试的一段；
  没有单测，后面每加一个工具都在赌。

### D4. 部署形态、域名与 HTTPS（影响 Day 16/29）
- **现状**：`BASE_DOMAIN=apps.localhost`、`APP_PORT_RANGE=9100-9199` 都是本地占位；
  没有 Traefik；后端 8000/前端 3000 直接绑 `0.0.0.0`。
- **需要你决定**：① 最终是「单机私有部署」还是「公网多租户 SaaS」；② 有没有域名；
  ③ 是否允许 80/443 与 Let's Encrypt；④ 宿主机是否允许 `deploy-service` 挂 docker.sock
  （Day 16 生成应用容器必需）。
- **建议**：先按「单机 + 域名 + Traefik」设计，避免 Day 16 返工。

### D5. 注册与租户模型
- **现状**：注册完全开放，任何人可注册并建团队；没有邮箱验证、找回密码、MFA。
- **需要你决定**：V1.0 是开放注册、邀请制，还是单租户（只给自己的团队用）？
- **建议**：私有部署场景直接关掉开放注册（配置开关），省掉一整套账号安全需求。

### D6. Skill 绑定语义
- **选项**：A. 跟随最新启用版本（现状）；B. Agent 版本锁定 Skill 版本 ID；C. 两者都支持，
  默认跟随、可锁定。
- **建议**：C。锁定是「可复现」的关键，但会显著增加 UI 与数据模型复杂度；如果 Day 12
  前不想动，至少在文档和 UI 上明确标注「Skill 更新会影响已发布 Agent」。

### D7. UI 组件库
- **现状**：全程手写 Tailwind，没有 shadcn/ui。Day 13–24 会出现表格、图表、对话框、拖拽图。
- **需要你决定**：是否在 Day 13 前引入 shadcn/ui（约半天适配）。
- **建议**：引入。继续手写会让后面 10 天的页面开发越来越慢，且交互一致性难保证。

### D8. 越南语审校
- **现状**：vi 词典是机器翻译，功能可用，但语气/术语未必地道。
- **需要你决定**：是否有母语同事可以过一遍；没有的话是否接受「机器翻译 + 标注」上线。
- **建议**：Day 19 前安排一次人工审校，越晚改成本越高。

### D9. 开发库测试数据
- **现状**：247 用户 / 203 团队全是 `check-*.ps1` 留下的；没有清理脚本。
- **需要你决定**：是否允许我清空开发库（保留 `.env` 与工作区卷）。
- **建议**：允许。我会加 `scripts/reset-dev.ps1`（只清测试账号与关联数据），并让自检脚本
  使用固定测试前缀，便于定期清理。

---

## 4. 遗漏盘点（按风险排序）

### 4.1 工程质量（P0，最该补）
- [ ] 0 个单元/集成测试；`tests/` 只有计划文档；模块内无 `tests/` 目录
- [ ] 无 CI（`.github` 不存在），无 pre-commit，无 ruff/black/eslint/prettier 配置
- [ ] 无 git tag / release 流程（镜像 tag 固定 `0.1.0`）
- [ ] 自检脚本依赖真实模型、串行执行 8–12 分钟、会污染数据库、偶发模型抖动
- [ ] 迁移只验证 `alembic check`，没有 downgrade / 回滚演练
- [ ] 无覆盖率统计；没有并发/压测

### 4.2 安全与运维（P0–P1）
- [ ] API 文档公开：`/api/v1/docs`、`/api/v1/openapi.json` 无需登录
- [ ] access/refresh token 存 `localStorage`，XSS 可窃取；无 CSP、HSTS、X-Frame-Options
- [ ] 后端错误文案硬编码中文，没有 `Accept-Language`；前端靠 code 映射，未登记的新 code 会漏中文
- [ ] 只有登录限流；注册、Skill 导入、Agent 执行、预览都可被刷
- [ ] 无请求体大小/并发限制（除工作区文件接口）
- [ ] 无数据库备份与恢复演练；无日志轮转与容量上限（compose 未配 `logging`）
- [ ] 无 `/metrics`、无告警、无链路追踪（Day 21 计划）
- [ ] `SECRET_KEY` 无轮换方案：换 key 会导致 Provider 密文与 refresh token 全部失效
- [ ] 沙箱有命令白名单，但网络出口未做白名单（`internal` 网络仍可出网，注释已承认）
- [ ] 无 LICENSE、无隐私政策/服务条款（若公网）

### 4.3 架构与容量（P1）
- [ ] Celery 的 `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` 已写进配置与 compose，
      但没有 worker 服务、requirements 里也没有 celery —— 目前是死配置
- [ ] 编排是进程内 asyncio：只能单进程跑；uvicorn 多 worker 会重复调度；
      重启只把 running 标成中断，不能自动续跑
- [ ] 无 SSE/流式输出（接口约定里有 SSE，未实现）；长任务全靠轮询
- [ ] 运行记录、事件、usage 无限增长，无归档/分区策略（Day 28 计划）
- [ ] Skill 列表无游标分页（`next_cursor`/`has_more` 字段预留但未实现）
- [ ] `SKILL_PROMPT_TOO_LARGE`、`SKILL_UNAVAILABLE` 两个错误码没有被自动化用例覆盖
- [ ] Agent `max_steps` 入库但未使用；单次运行不可取消（只有图可暂停）
- [ ] M04 无价格表/成本估算、无按团队配额、无 tool calls/多模态/流式
- [ ] 前端无 e2e、无错误边界、无骨架屏、无 a11y 检查、无移动端验收

### 4.4 功能缺口（按 ROADMAP 后续，属正常未开始）
- [ ] Day 11 工具调用：Agent 还不能读写项目文件、不能执行命令（沙箱与白名单已就绪）
- [ ] Day 12 端到端：还没有跑过一次「需求 → 可运行的小系统」
- [ ] Day 13–19：编辑器/diff、自动测试、构建、Traefik 部署、运行监控、版本回滚
- [ ] Day 20–25：四级权限、成本、模板、应用市场、双看板、项目级 Skill
- [ ] Day 26–30：安全加固、异常恢复、性能、干净主机部署、V1.0 发布

### 4.5 文档与资产（P2）
- [ ] `docs/api`、`docs/database`、`docs/deployment`、`docs/security`、`docs/requirements` 全空
- [ ] Day 10 没有截图（Day 1–9 每天都有，`docs/screenshots/` 缺失 day10-*）
- [ ] ROADMAP 进度与最终指标表已过期（本轮已修正 Phase 2 到 5/7、AI/Agent/Skill/多语言四项）
- [ ] 无用户手册、部署手册（Day 29–30 计划）
- [ ] 无 CHANGELOG 之外的发布说明模板

---

## 5. 建议的接下来 3 天

| 顺序 | 内容 | 理由 |
|---|---|---|
| 0.5 天 | pytest 最小集（错误码契约、团队隔离、Skill 注入）+ GitHub Actions + 备份脚本 | Day 11 开始真正写文件，先有安全网 |
| Day 11 | 工具调用：`read_file` / `write_file` / `list_dir` / `run_command` / `git_*`，步数预算 + 审计日志 | 沙箱、白名单、路径校验都已就绪，是纯增量 |
| Day 12 | 端到端「客户信息管理系统」：真实项目 + 预算上限 + 失败重试 | 这是 Phase 2 的验收点，也是第一个可演示成果 |
| 并行 | Day 10 截图、dev 数据清理脚本、D2/D4 决策落地 | 不阻塞主线 |

---

## 6. 本轮已顺手修正

- ROADMAP：Phase 2 进度 4/7 → 5/7；最终指标表 AI 引擎 / Agent / Skill / 多语言 四项改为实际状态。

---

## 7. 跟进（2026-12-04，需求方已拍板）

| 决策 | 结论 | 状态 |
|---|---|---|
| D1 远端仓库 | `github.com/meah-rad/Ai_factory` | ✅ 已推送 main（2a72fb3 起） |
| D2 模型与预算 | 测试期继续用现有两家；正式由用户自配，额度不限 | ✅ 保持现状 |
| D3 测试与 CI | 采用 | ✅ 29 条单测 + GitHub Actions（lint-imports / pytest / typecheck / build） |
| D4 部署形态 | 内网单机，自建域名 + 自签证书 | ✅ `ADR-026`，`deploy/certs/` 与备份纳入 |
| D5 身份体系 | 先自注册，后续接飞书 | ✅ `ADR-026` 预留 `m01_user_identities` 映射 |
| D6 Skill 版本策略 | 跟随最新 + 项目可锁定 | ⬜ 项目绑定版本字段随 M02/M05 联调补 |
| D7 UI 组件库 | 引入 shadcn/ui | ⬜ 待前端迭代时迁移 |
| D8 越南语 | 不人工校验 | ✅ 选型声明写入 ADR-015 附录即可 |
| D9 开发库清理 | 清理 | ✅ 默认删 `@example.com` 测试账号，保留 `demo@aifarch.local` / `xinplus@ai.com` |

配套：`scripts/backup.ps1`（pg_dump + 工作区卷 + 证书 + manifest）、`scripts/reset-dev.ps1`
（安全模式 / `-Full`）、`scripts/test.ps1`、`backend/.importlinter` 补 M05 契约（15 kept）。

仍未解决（保留在清单里，不阻塞 Day 11）：API 文档公开、token 存 localStorage、错误文案未按
`Accept-Language` 本地化、无 `/metrics` 与日志轮转、编排为进程内 asyncio（重启标中断）。
