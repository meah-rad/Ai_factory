# ROADMAP — 30 天执行计划与验收标准

> 原则：**每天必须有可验证的产物**。不接受「写了一堆代码但跑不起来」。
> 状态图例：✅ 完成 · 🟡 进行中 · ⬜ 未开始 · ⏸ 阻塞

---

## 总进度

| 阶段 | 天数 | 主题 | 状态 |
|---|---|---|---|
| Phase 1 | Day 1–5 | 基础设施与架构 | ✅ 5/5 |
| Phase 2 | Day 6–12 | AI 核心引擎 | 🟡 5/7 |
| Phase 3 | Day 13–19 | 软件生产流水线 | 🟡 5/7 |
| Phase 4 | Day 20–25 | 团队化与产品化 | ⬜ 0/6 |
| Phase 5 | Day 26–30 | 稳定性、安全与验收 | ⬜ 0/5 |

---

## Phase 1：基础设施与架构（Day 1–5）

**目标**：建立可持续开发的项目骨架，做到「能跑、能测、能提交」。

### Day 1 — 项目初始化与架构冻结 ✅

| 交付物 | 状态 |
|---|---|
| Git 仓库 + 目录骨架 | ✅ |
| `ARCHITECTURE.md`（分层、ADR、安全边界） | ✅ |
| `MODULES.md`（M01–M11 边界契约） | ✅ |
| `API_CONVENTIONS.md`（错误码表、分页、SSE、i18n 约定） | ✅ |
| `README.md` / `ROADMAP.md` / `CHANGELOG.md` | ✅ |
| `docker-compose.yml` + `.env.example` | ✅ |
| ADR-015 三语方案 / ADR-016 使用分析（Day 1 追加需求） | ✅ |

**Day 1 需求变更**：① 多语言中/英/越升为 P0，且按「语言注册表 + 字段映射」实现，
后续加语言零代码（ADR-015）；② 新增 M11 应用使用分析与运营（ADR-016）。
两者都已进入本 ROADMAP（Day 2 / 16 / 17 / 20 / 23 / 24），且改变了最终验收指标。
Day 24 的「开发过程可视化」**不删除**，与运营看板并列交付。

**验收**：`docker compose up -d --build` 后 frontend / backend / postgres / redis 四服务全部
`healthy`，`GET /health` 返回 DB 与 Redis 均 `ok`。

### Day 2 — 基础框架 ✅

- [x] Next.js + Tailwind + shadcn/ui 初始化，App Router 目录与布局
      （**未引 shadcn/ui**：本日只有静态页，手写 Tailwind 组件够用；等 Day 3 出现表单/对话框再引，
      避免把一天时间花在组件库适配上）
- [x] FastAPI 应用装配：中间件、异常处理器、`/api/v1` 路由挂载
- [x] `core/config.py`（pydantic-settings 启动即校验）、`core/db.py`（async SQLAlchemy）、`core/redis.py`
- [x] Alembic 初始化 + 首个迁移 `0001`（语言注册表），容器启动时自动 `upgrade head`
- [x] `core/errors.py` 统一错误包 + `core/logging.py`（request_id）
- [ ] `import-linter` 契约（把 ARCHITECTURE §4.2 的 5 条规则写成 CI 检查）→ 顺延到 Day 3
- [x] 前端 `lib/api.ts` 客户端封装 + 健康检查页
- [x] **i18n 骨架（ADR-015）**：`m01_locales` 注册表 + 种子（zh-CN/en/vi），装 `next-intl`，
      建 `messages/{zh-CN,en,vi}.json`，`/[locale]` 路由前缀 + middleware 语言协商 +
      **由注册表渲染的语言切换器**（不硬编码三个按钮）
- [x] **字段映射约定**：可翻译字段统一 `*_i18n jsonb`，`translate()` 回退链只在 M01 实现
- [x] **i18n 防线**：`scripts/check-i18n.ps1`（词典 key 集合必须完全一致 + 无空值 +
      注册表里的每个启用语言都有对应词典 + 快照不是乱码 + 代码里无硬编码语言码），
      接进 `scripts/check.ps1`（第 6 步）
- [x] `scripts/sync-locales.ps1`：从注册表生成 `frontend/config/locales.json` 与
      `frontend/i18n/messages.generated.ts`（把「数据库里的语言清单」桥接成打包器能静态看到的 import）
- [x] 响应统一声明 `charset=utf-8`（PS 5.1 的 `Invoke-RestMethod` 会按 ISO-8859-1 解码无 charset 的 JSON，
      语言名会被写进快照成乱码，靠截图才发现）

**验收**：登录页/首页可访问；`/health` 正常；错误响应符合约定；
同一页面在 `/zh-CN`、`/en`、`/vi` 三语下均无缺 key（切换器可切，`/` 307 到默认语言）；
`GET /api/v1/i18n/locales` 返回注册表内容；`scripts/check.ps1` 6 步全绿。

### Day 3 — 用户与团队管理 ✅

- [x] M01 全部表 + 迁移 `0002`（users / teams / team_members / refresh_tokens），`alembic check` 无漂移
- [x] 注册、登录、刷新、登出；JWT（HS256 15min）+ refresh 7 天**一次性轮换**，旧令牌重放 → 整条 family 撤销
- [x] 团队创建、成员添加、角色变更、移除；最后一名 owner 不可降级/移出；admin 只能管 member/viewer
- [x] RBAC 权限矩阵 8 项 + `require_permission()`；非成员 404、权限不足 403（`AUTH_EMAIL_TAKEN`、`RATE_LIMITED` 已登记 §8）
- [x] 团队隔离落仓储层（`team_id` 只在 service 通过 `principal.membership()` 取得）
- [x] 登录限流：Redis 计数，15 分钟窗口 10 次失败 → 429 + `Retry-After`，Redis 故障 fail-open
- [x] 前端：登录/注册页接真接口、`lib/session.ts`（localStorage）、`lib/api.ts` 401 单飞刷新重试、团队切换器
- [x] **`import-linter` 契约**（Day 2 顺延项补齐）：3 条契约 3 kept / 0 broken，`api → repo` 直连被拦
- [x] `scripts/check-auth.ps1`（13 组断言）+ `scripts/check.ps1` 扩到 **8 步**
- [x] 三语词典扩到 95 key（新增 `auth` / `account` 与 7 个认证错误码文案）

**验收**：两个团队的数据互不可见（跨团队访问返回 404）；`scripts/check.ps1` 8 步全绿；
错误码语义见 `API_CONVENTIONS.md` §9.0，设计取舍见 `ADR-017`。

> 未做（不阻塞 Day 3 验收）：**shadcn/ui 仍未引入** —— 登录/注册/团队切换都是手写 Tailwind，
> 视觉统一且体积更小；等 Day 4 出现表格与项目表单时再评估，避免为了「用了组件库」而引 200KB 依赖。


### Day 4 — 项目管理中心 ✅

- [x] M02 表 + 迁移（`0003_create_m02_projects`：项目 / 需求版本栈 / 项目配置三表）
- [x] 项目 CRUD、slug 唯一（部分唯一索引）、状态机与归档只读
- [x] 技术栈配置（5 键白名单）、需求描述（版本栈，只追加）
- [x] Git 地址配置与校验（https / ssh / `git@host:path` 三种形态）
- [x] 前端项目列表/详情/创建表单（三语、按团队隔离、归档/恢复/软删除）

**验收**：可创建并管理多个独立项目，归档后只读。
Day 4 实测：`scripts/check-project.ps1` 16 组断言通过（需求 v1→v2、非法状态流转 422、
归档后写 409、跨团队 404、member 删项目 403、配置 PATCH `null` 删键），`scripts/check.ps1` 9 步全绿。
ADR-018 记录需求版本栈、软删除与状态机的取舍。
**未做**：项目恢复 UI（V1.1）、需求 diff 视图（Day 13）、项目级成员权限（Day 20）、
shadcn/ui 仍未引入（手写 Tailwind 已够用，等 Day 6 表格/对话框再评估）。

### Day 5 — 开发环境与 Git ✅

- [x] M06 工作区：`ensure_workspace`（幂等）、`git init -b main`、`.gitignore`、首个提交
- [x] 文件读写接口（`tree/file/git status/log/commit/exec`，路径越界 → 400、`.git/` 拒绝、`O_NOFOLLOW`）
- [x] 沙箱镜像 `aifactory/sandbox:0.1.0` + 独立 `sandbox` 服务（**不挂 docker.sock**、`internal` 网络、只被 backend 调用）
- [x] 项目目录挂载（命名卷 `aif-workspaces`）与资源限额（`mem_limit 1g`、`pids_limit 256`、`read_only` + `tmpfs /tmp`、`cap_drop ALL`）
- [x] 前端文件树只读视图 + 文件预览 + Git 状态/提交历史 + 提交表单（三语）
- [x] 命令白名单 24 个、无 shell、`git` 禁网络与仓库外操作、输出 256KB 截断、120s 超时
- [x] `scripts/check-workspace.ps1`（25 组断言）+ `scripts/check.ps1` 扩到 10 步

**验收**：在隔离容器内创建文件、执行命令、`git commit` 成功 —— `check-workspace.ps1` 全绿；
沙箱拒绝 `sh -c id`、`git push`、`git -c core.pager=sh log`（403），`cat /etc/passwd` 被路径校验拦下（400）。

Day 5 实测：`check.ps1` 10 步全绿（五容器 healthy、三语 12 个页面、219 个 i18n key、8 条分层契约、
认证、项目、工作区）。ADR-019 记录工作区路径推导、沙箱边界与白名单取舍。
**未做**：文件编辑 UI（只读预览，Day 13 做编辑器）、diff 视图（Day 13）、
分支/worktree 多开（V1.1）、沙箱内依赖缓存卷（Day 15 构建时再评估）、
`--no-cache` 之外的镜像预热脚本（Docker 官方 → 华为云 SWR 的兜底已写进 README）。

---

## Phase 2：AI 核心引擎（Day 6–12）

**目标**：AI 真正能完成开发任务，而不是生成一段代码。

### Day 6 — 模型接入层 ✅
- [x] M04 Provider 抽象 + OpenAI Compatible 客户端（`GET /models`、`POST /chat/completions`）
- [x] 多模型配置、API Key AES-GCM 加密存储与脱敏（`last4`，明文永不回传）
- [x] 连接测试接口、Token 计量（`m04_usage_events`，成功与失败都记）
- [x] 多地址故障转移（网关域名含 TLS 坏 IP 时的兜底，ADR-021）
- [x] 前端供应商管理页（三语）+ `scripts/check-models.ps1`
**验收**：A6API（`gpt-6-sol`）与 Loctek（`glm-5.3-flash`）两家实测 `test ok` / `chat "pong"`，切换只改 provider_id，不改任何 Agent 代码。
**实测**：A6API 3473 token / 4.9s（网关把 18 字提示计成 3468 token）；Loctek 68 token / 2.3s。
**未做**：流式输出与连接复用、`tool calls`、多模态、价格表与金额折算（Day 21）、`kind` 仅 `openai_compatible`。

### Day 7 — Agent 基础框架 ✅
- [x] M03 Agent 定义模型（`m03_agents` + `m03_agent_versions` 不可变版本）
- [x] 执行器（单轮）、结构化输出解析（`output_schema` + JSON 围栏剥离 + 截断单独归因）
- [x] 四个内置角色模板（planner/architect/coder/tester，只读常量）
- [x] 前端 Agent 管理页（三语）+ `scripts/check-agents.ps1`
**验收**：可创建、配置、执行一个 Agent 并拿到结构化结果。
**实测**：glm-5.3-flash 跑 Planner，`tasks=9`、`tokens=4085`、`latency≈65s`，JSON 正确解析出 `summary` + `tasks`。
**未做**：工具循环（`max_steps` 已入库但只执行单轮）、Tool calls 协议、流式、运行中途取消（Day 8–9 随调度一起做）。

### Day 8 — 多 Agent 调度 ✅
- [x] Planner / Architect / Coder / Tester 四个内置 Agent（模板只读，实例入库）
- [x] 任务分配、状态流转、结果传递、失败重试、运行日志

**实测**（`scripts/check-pipeline.ps1` 转正后每天跑）：
- 四角色链 `planner → architect → coder → tester` 全部 `succeeded`，一次约 2 分钟、`tokens≈8.3k`。
- 每步都有 `attempts`、`started_at/finished_at`、tokens、输出；落 `m03_pipeline_steps`。
- 缺角色 → 409 `PIPELINE_ROLE_MISSING`（`details.missing` 指明缺哪个）；
  新建后立刻取消 → 202 且 `status=cancelled`；终态再取消 → 409 `PIPELINE_INVALID_STATE`；
  跨团队 → 404；他人团队列表 → 0 条。

**未做**：DAG 与并行（Day 9）、工具调用（Day 11）、流式、步骤级人工确认。

### Day 9 — 任务编排引擎 ✅
- [x] 任务 DAG 建模与环检测、依赖就绪调度
- [x] 串行/有限并行、暂停/恢复、执行超时
**实测**：菱形图（planner → architect ‖ coder → tester）4 节点 4 边跑通，architect 与 coder 执行时间重叠（并行证据），
`total_tokens=9664`；`running` 时暂停生效、恢复后继续到 `succeeded`；成环图建图即 422 并给出环上节点；
迁移 0008 把 Day 8 的 15 条流水线（60 节点 / 45 边）搬入新表，`m03_pipelines` 已删除。
**未做**：运行中改图（V1.0 建图后结构固定）、条件边与失败分支、拖拽式图编辑器。
**验收**：✅ 复杂需求拆成多子任务并按依赖顺序执行，可暂停/恢复、可重试单节点、单节点超时归因 `STEP_TIMEOUT`。

### Day 10 — Skill 中心 ✅
- [x] SKILL.md 规范解析、元数据、分类
- [x] 版本不可变、启用/禁用、绑定 Agent
**实测**（`scripts/check-skills.ps1`，26 组断言 + 1 次真实模型执行）：
- 同一份 SKILL.md 重复导入 → 409 `SKILL_VERSION_CONFLICT`；发布 v2 后 `current_version=2`，
  `GET .../versions/1` 的原文仍是旧内容（不可变）；复用 semver / 同内容 / key 不匹配分别 409/409/422。
- 绑定不存在的 slug 建 Agent → 422 并给出 `details.missing_skills`；跨团队读 → 404 `SKILL_NOT_FOUND`，
  另一团队可用同名 slug 独立导入。
- 真实 glm 调用：绑定 Skill 的 Agent 输出首行出现 `SKILL-OK`（正文要求），`run.skills[0]` 记录
  `slug/version=2/injected=true`，`tokens=193, latency=3385ms`；停用后 preview 注入字符数归零。
- 三语 415 key；`/skills` 前端页面通过三语渲染检查；`alembic check` 无漂移（head `0009`）。
**未做**：项目级绑定（`m05_project_skills`）、Skill 间依赖、内容安全扫描、语义化升版校验（只防重复不判语义）。
**验收**：✅ Agent 能按配置加载指定 Skill 并影响输出。

**Day 10 后的工程化补强（2026-12-04，对应 `docs/REVIEW-Day1-10.md` 的 D1–D9）**：
- [x] 代码推到 `github.com/meah-rad/Ai_factory`；ADR-026（内网 + 自签证书 + 飞书身份预留）。
- [x] 22 条 pytest（SKILL.md 解析、错误码契约）+ `scripts/test.ps1` + GitHub Actions CI。
- [x] `backup.ps1`（库 + 工作区卷 + 证书）、`reset-dev.ps1`（默认只清 `@example.com`，`-Full` 清空）。
- [x] import-linter 补 M05 契约（15 kept），并修正 `m03_agents/api/graphs.py` 直连 repo 的历史债。
- [ ] 项目级版本锁定（D6）、shadcn/ui 迁移（D7）——随前端/M02 迭代补。

### Day 11 — 工具调用 ✅
- [x] 文件读写、命令执行、Git 操作、测试/构建命令
- [x] 工具权限（白名单 + 步数预算）
**验收**：Coder Agent 能真实修改项目文件并执行命令。

**实测（2026-12-04）**：7 个工具 `read_file` / `write_file` / `list_dir` / `run_command` /
`git_status` / `git_diff` / `git_commit` 注册在 M06，M03 只依赖 `core/tool_runtime.py`（import-linter
15 kept / 0 broken）。真实 glm 运行一次：`status=ok tokens=2527 latency=18891ms`，
`tool_calls=2`（`write_file` 写 `tools-day11.txt` → `git_status` 确认工作区脏），
`m03_agent_tool_calls` 落 2 行。边界用例全部通过：未注册工具 422 `AGENT_TOOL_UNKNOWN`、
无项目 422 `AGENT_PROJECT_REQUIRED`、跨团队 404 `AGENT_NOT_FOUND`、参数不是 JSON→
`TOOL_ARGUMENTS_INVALID` 回给模型自纠；超 `max_steps` 由循环硬失败 422 `AGENT_STEPS_EXCEEDED`。
**未做**：同轮多个工具调用的并行执行、工具级审批（Day 26 安全加固再收紧）、
流式输出工具调用、`run_command` 的超时自定义（沿用沙箱默认 30s）。

### Day 12 — 完整 AI 开发链路 ✅
- [x] 端到端：需求 → Planner → Architect → Coder → Tester → 修复 → 结果
**验收**：完成「客户信息管理系统（增删改查）」真实开发任务。
**落地**：`m03_dev_runs` + `m03_dev_steps`（迁移 0011），`dev_service` 固定四角色
（显式 ID 或按角色解析，Coder 必须带 `read_file/write_file/list_dir`）+ `dev_runner`
后台串行执行：plan → design → code → 平台测试 →（失败带输出进 fix）→ tester → summary。
测试由平台确定性执行 `python -m unittest discover -v`，退出码与输出入库；同一项目
同时只允许一个 pending/running 运行，可取消（阶段边界生效）。
**实测**（`scripts/check-day12.ps1`，真实 glm）：`status=succeeded`、`test_exit_code=0`、
`steps=5`、`total_tokens=54290`、耗时 226s；工作区生成 `app.py` 与
`tests/test_customers.py`；阶段耗时 plan 23.8s / design 22.4s / code 125.8s /
tester 54.0s。16 步全量自检通过（契约仍 15 kept / 0 broken、三语 469 key）。
**未做**：同项目并行运行、失败自动重跑整个设计阶段、测试覆盖率采集、前端实时日志流。
**已知取舍**：推理模型（glm-5.3-flash）在 architect 阶段给 14000 tokens 会被网关 504；
四阶段预算压到 3000/5000/8000/4000 并限制输出字数后稳定（ADR-028）。

---

## Phase 3：软件生产流水线（Day 13–19）

### Day 13 — 开发工作区可视化 ✅
文件树 / 查看 / 编辑 / diff / Git 状态（Agent 执行过程的实时视图统一放在 Day 24，避免两处各做一半）。

- [x] `GET /projects/{id}/workspace/git/diff?path=`：unified diff，≤200,000 字符，
  `path` 为空 = 整个工作区；**未跟踪文件合成 `new file` diff**（单文件与全量都覆盖）
- [x] 工作区页面：只读态「编辑 / 查看 diff」，编辑态等宽 `textarea` +「保存 / 取消」，
  保存复用 `PUT /workspace/file`（路径归一、符号链接防逃逸、归档只读）
- [x] 新建文件（相对路径，创建后进入编辑态）、diff 按行着色、空/截断提示
- [x] 自检 `check-day13.ps1`：树/编辑读回/status ` M`/`-v1 +v2` diff/未跟踪 diff/
  全量 diff/提交后干净且 log 递增/`../etc/passwd` 400/跨团队 404/member 可读
- 实测：`check-day13.ps1` 全绿；`check.ps1` 扩到 17 步；i18n 481 key；前端构建通过。
- ADR-029 记录「diff 实时计算不落表、编辑复用写接口、不做自动保存」的取舍。
  **未做**：语法高亮、按 commit 查看历史 diff（接口已预留 `base/target` 扩展空间）、
  协同编辑与文件冲突提示（V1.1）。

### Day 14 — 自动化测试 ✅
单测执行、结果采集、失败归因、错误回传 Agent、自动修复任务。

**Day 14 实际交付（M07 测试中心，ADR-030）**：执行复用沙箱（`python -m unittest discover -v`，
超时 120 秒、最多并行 2 个），结果落 `m07_test_runs` / `m07_test_cases` 两张表（迁移 0012）；
用例解析与归因是纯函数，原始输出可重放；通过与否由退出码与计数判定，不由模型自评。
`check-day14.ps1` 真实跑通「2 条通过 → passed；2 通过 + 1 失败 + 1 异常 → failed」，
断言 `tests/test_fail.py:6`、`1 != 2`、归因 assertion/runtime、汇总 6 用例 4 通过
（通过率 0.6667）、趋势 2 点、跨团队 404。原计划里的 `m07_fix_attempts` 未落地：
Day 12 的 `DEV_RUN` 已承担「失败 → 修复 → 复测」，不建第二套状态机。
`check.ps1` 扩到 18 步，后端单测 41 条。

### Day 15 — 构建系统 ✅
Dockerfile 模板、镜像构建、构建日志、失败处理、版本标识。

**Day 15 实际交付（M08 构建，ADR-031）**：独立 `builder` 容器是唯一持有 `docker.sock` 的服务
（backend 只通过内网 HTTP + `X-Builder-Token` 调用，不 import docker SDK）；工作区已有
`Dockerfile`/`docker/Dockerfile` 时以项目为准，否则按技术栈（python/node/static/unknown）生成并
写回工作区；tag 固定 `aifactory/apps/<slug>:v<N>`，`version` 按项目单调递增，`commit_sha` 作为回溯标识。
构建结果落 `m08_images`（迁移 0013），日志、退出码、镜像 ID、大小、耗时全量入库；同一项目同时只允许一个
pending/building 构建（409 `BUILD_ACTIVE`），后台任务异常也强制收敛到 failed，不允许停在 building。
`check-day15.ps1` 真实构建出 `aifactory/apps/<project>:v1`（45,291,059 字节，1.7 秒，命中本地层缓存），
宿主机 `docker image inspect` 命中；第二次构建版本自增为 v2；跨团队与不存在构建均 404。
基础镜像固定为本地已有 tag（`python:3.12-slim-bookworm` / `node:22-alpine` / `nginx:1.27-alpine`）：
内网镜像源 `docker.nju.edu.cn` 对 `python:3.12-slim` 返回 403，固定 tag 让构建不依赖外网。
**未做**：push 到镜像仓库（V1.1）、构建缓存卷、多架构镜像、构建并发 >1。

### Day 16 — 应用部署 ✅
容器创建、启停、端口管理、访问地址、环境变量；引入 Traefik 路由。
**M11 前置**：Traefik 打开 `accesslog`（JSON）落到 `aif-traefik-logs` 共享卷
—— 这一步必须在任何应用上线前完成，否则上线期的数据永久缺失（ADR-016）。

**实际交付（2026-12-04）**：`m08_deploy_targets`（域名 + 9100–9199 固定端口 + env）与
`m08_deployments`（revision 自增、日志、失败码）；8 个部署接口，异步 202 + 轮询，
同项目并发 409；builder 新增 `/containers/run|stop|start|inspect`，固定 argv 与容器名白名单；
真实容器 + Traefik Host 访问通过（`day16-c81cb919.apps.localhost` → 9103），stop/start 与
`revision=2` 验证通过；前端 `/projects/[id]/deploy` 页与三语 35 key。
**已知取舍**：本机 Traefik v3.1 的 Docker provider 与 Engine 29（最低 API 1.44）不兼容，
升级镜像又拉不到，因此**路由改由 builder 写 file provider 动态 YAML**（`aif-traefik-dynamic` 卷，
`.yml.off` 表示停止）；`DOCKER_API_VERSION=1.44` 保留，未来可切回 Docker provider。
**未做**：TLS/443（按 ADR-026 由内网反向代理终结）、容器日志采集（Day 17/27）、健康探针、
多副本与滚动更新（V1.1）。

### Day 17 — 运行管理 ✅
容器状态、重启、日志、异常检测、CPU/内存监控。
**M11 建表与管线**：`m11_*` 五表 + `analytics.ingest_traefik` / `rollup_day` 两个后台任务
+ 「应用使用」基础接口（`usage` / `apps`）。
**实际交付**：M09 两表（`m09_container_stats`、`m09_log_entries`）与五个接口
（runtime 总览/立即采样/采样历史/日志/重启）；M11 五表（`m11_visit_events`、
`m11_app_metrics_daily`、`m11_app_scorecards`、`m11_ingest_cursors`、`m11_project_notes`）
与三个接口（项目 `usage`、团队 `apps`、手动 `ingest`）；lifespan 启动 30s 采样与 60s
采集/汇总/清理（ADR-033，不用 Celery）。前端新增运行监控页、使用分析页与团队分析页。
**实测**：真实部署后 `runtime` 返回 running、采样 `cpu=0.02% / mem=13.11MB`、容器日志可读、
重启后仍可访问；经 Traefik 访问 5 次（含 1 个 500）后采集 `pv=6, uv=1, errors_5xx=1,
p95=2ms`；非法 range 422、member 采集 403、跨团队 404。
**未做**：Prometheus 指标导出、日志 SSE 流、采样阈值可配置（Day 18 之后）。

### Day 18 — 版本管理与运行加固 ✅（2026-12-05）

历史版本回滚（迁移 0017 + `POST /deployments/{id}/rollback` + 前端按钮 + 三语文案）、
应用容器资源上限（builder 固定注入 + compose 平台 limits）、部署后旧容器/路由清理、
每日孤儿巡检与磁盘水位告警（ADR-034）。

**按决策未做**：Git commit/tag、Release 记录、开发版 vs 发布版区分——推迟到 Day 30 前
（`docs/DECISIONS-2026-12-04.md` §2）。

**模型切换（2026-12-07 完成）**：门户授权 `deepseek-flash` 后切换，脚本选型 `glm*`→`deepseek*`，
预算 planner 2000 / architect 4000 / coder 6000 / tester 3000；`check-agents`/`check-graph`/
`check-day12`/`check-skills`/`check-tools` 全部通过。Qwen3.8-27B-AWQ 仍未在 `/models` 暴露
（403），未采用（ADR-034 §5）。

### Day 19 — 完整生产流水线 ✅（2026-12-07）

打通：需求 → PRD → 任务 → 开发 → 测试 → 构建 → 发布 → 运行（ADR-035）。

- 新增 M12 `m12_production_runs` / `m12_production_steps`（迁移 0018），八段固定流程，
  每段独立状态、输入输出与 Token；同项目同时只允许一条 `pending/running`。
- `POST /projects/{id}/production-runs`、列表/详情、`cancel`、`retry`；后台每段重建
  Principal，权限变更立即生效；取消在段边界生效；重试是新 Run 整条重来。
- 前端 `/projects/{id}/production` 一键生产页、八段进度、取消/重试与下游链接。
- 构建前自动补 `requirements.txt`，部署对 `DEPLOY_IMAGE_MISSING` 做 60 秒重试。

**验收**：`scripts/check-day19.ps1` 真实跑通一次无需人工写代码的端到端小软件生产
（八段 succeeded、`app_url` 200、容器资源限制正确、取消/重试/跨团队 404）。

---

## Phase 4：团队化与产品化（Day 20–25）

### Day 20 — 团队权限与资源隔离 ✅
项目/API Key/Skill/应用四级权限，成员权限差异可验证；新增 `analytics:read`（viewer 限概览）
与 `analytics:export`（owner/admin）两档（ADR-016）。**已完成（ADR-036）**：项目成员白名单
（`m02_project_members`，迁移 0019）、`deploy:execute` 从 `project:write` 拆出、
scorecard/CSV 两档、团队成员页与项目成员页、`check-day20.ps1`。

### Day 21 — 模型与成本管理 ✅
调用记录、Token 统计、费用估算、按 Agent/项目聚合、失败记录；Prometheus `/metrics` 暴露实时资源。
**交叉视图**：项目成本 vs 使用量（每 UV 的 AI 成本），为 Day 24 的投入产出判断提供右半边数据。

**实测**：迁移 0020 给 `m04_usage_events` 加 `cost_usd/agent_id/agent_name`；价格存
`m04_providers.models` 的 `input_usd_per_1m/output_usd_per_1m`。`check-day21.ps1` 用
`gpt-6-sol` 真实调用一次 Agent：3510 token、`$0.003531`，按 Agent 归因、事件含成本、
项目 cost-view 非零；`/metrics` 输出容器与近 24h 模型四类指标。128 个单测通过。
**未做**：价格自动同步供应商官网、按项目/Agent 的预算告警、Prometheus 服务端与 Grafana（Compose 里没有，指标端点先就绪）。

### Day 22 — 模板中心 ✅
`crud-admin` / `data-insight` / `internal-tool` 三模板，导入/复制/初始化/关联 Skill；
模板内置 i18n 脚手架与 `aif_sid` 访问标识 cookie（让新应用能产出精确 UV）。

**实测**：`check-day22` 用 `crud-admin` 实例化 8 文件项目，构建/部署后端口返回
「客户管理后台」，`aif_sid` cookie + beacon 204；复制出 `crud-admin-team`；
`internal-tool/initialize` 套用到空项目；`test.ps1` 136 passed。

### Day 23 — 应用市场 ✅
应用列表、介绍、发布、访问、复制、团队内共享；**卡片显示本周访问人数 / 周环比 / 潜力评分**
（数据取 M11 `team_overview`，M10 只展示不计算）。

**实现**：`m10_market_apps` 存上架元数据与可见性；`/market/apps` 上架/修改/下架/复制；
M11 `/analytics/team` 增加 `uv_prev_week`/`wow_pct`；前端 `/market` 并行取市场与分析，
按 `project_id` 合并卡片。`check-day23` 实测：模板实例化 → 构建 → 部署 → 上架 →
搜索/详情/复制/下架/私有可见性全部通过，`test.ps1` 141 passed。

### Day 24 — 开发过程可视化 + 运营看板 ✅
两件事都做（需求方确认：任务量不是问题，不要砍需求）：

- **A. 开发过程可视化**：Agent 工作状态、当前任务、执行日志、任务耗时、Token 消耗、错误提示。
- **B. 运营看板（M11）**：团队总览（全部应用按 score 排序）、单应用明细（PV/UV/错误率/P95/资源）、
  评分因子分解与 A/B/C/D 建议动作、时间范围 24h/7d/30d、CSV 导出（不含 `ip_hash`）。

**验收**：用户既能看懂「AI 正在做什么、为什么失败」，也能看到「本周多少人访问、消耗多少资源、
这个项目值不值得继续做」，且分数可展开解释。两个页面都要能独立打开、互不阻塞。

**实测（2026-12-07）**：`check-day24.ps1` 通过；`/analytics/overview` 与 CSV 正常；
项目 Skill 绑定/固定/解绑与跨团队 404 通过；增量开发运行带 `requirement_id`、`incremental`、`base_commit`；
开发页显示当前 stage、总耗时、总 Token 与每步耗时。

### Day 25 — Skill 复用与项目迭代 ✅
项目 Skill 绑定、版本记录、需求修改、基于已有代码增量开发、再次测试发布。

---

## Phase 5：稳定性、安全与正式验收（Day 26–30）

### Day 26 — 安全加固 ✅
API Key 加密、权限校验、容器隔离、文件访问限制、命令白名单、日志审计、网络限制。
**红线**：Agent 不得获得宿主 Docker Socket 的无约束访问。

**已完成**：审计日志（m01_audit_logs + 变更中间件 + 登录显式记录 + /settings/audit，team:manage）、Windows 盘符与 .. 逃逸拒绝、应用容器 --cap-drop ALL --security-opt no-new-privileges:true、沙箱无 docker.sock/rootfs 只读/cap-drop ALL。
**实测**：check-day26 通过；166 单测；861 三语键；全量 29 步。

### Day 27 — 异常恢复 ✅
Agent 超时、任务重试、worker 重启恢复、容器异常重启、DB 备份、状态恢复；
**M11 定时任务纳入恢复范围**：漏跑的 `rollup_daily` / `score_apps` 要能按区间补算。

- 实测（2026-12-08）：`check-day27.ps1` 通过——重启后 dev/production/deploy 的 running 记录分别变为
  `DEV_RUN_INTERRUPTED`/`PRODUCTION_INTERRUPTED`/`DEPLOY_INTERRUPTED`，运行中步骤失败、未开始步骤跳过；
  `POST /analytics/backfill` 200；备份 2.82 MB 且 `pg_restore -l` 可读；容器被 `docker stop` 后自动恢复 running。
  `test.ps1` 176 passed；全量 `check.ps1` 30 步通过。

### Day 28 — 性能与稳定性 ✅
多用户并发、多项目并行、API 压测、容器资源限制、日志容量、索引优化；
**M11 分区与清理**：`m11_visit_events` 按天分区、30 天前归档删除，Traefik 日志轮转 + 解析失败告警。

实测（2026-12-08）：`scripts/bench_day28.py` 在 backend 容器内跑 API 120 请求 / 6 并发，
0 错误、68.86 rps、p95 116.9 ms；经 Traefik 访问两个复用镜像的应用容器 24 请求 / 4 并发，
0 错误、64.95 rps、p95 71.5 ms。`rotate-traefik-log.ps1` 实测 `24510 -> 0 bytes`；
`POST /analytics/retention {days:30}` 删除 90 天前事件后 count=0；`ix_m02_projects_team_created` 已建。
`test.ps1` 182 passed；`check-day28.ps1` 通过；全量 `check.ps1` 增加第 28 步。
分区未在本轮引入：先用索引 + 显式保留清理，理由见 ADR-043。

### Day 29 — 完整部署与业务验收 ✅
干净 Docker 主机上按部署文档独立安装、初始化、建团队、配模型、建项目、生成并发布软件。

**实测（2026-12-08）**：`scripts/clean-deploy-acceptance.ps1` 生成独立 Compose 项目
`farchclean`（独立容器/卷/网络，端口 8088/18000/13000/9200-9299），用空数据库启动 7 个服务，
`scripts/check-day29.ps1` 从注册、建团队、配 deepseek、四角色 Agent、建项目到八段生产全部成功：
`project=day29-136d`、`elapsed=118s`、`tokens=157419`、应用页面 200、容器限制正确；
结束后 `down -v` 清空临时栈，主栈数据未受影响。部署手册见 `docs/DEPLOYMENT.md`。

### Day 30 — V1.0 发布 ✅
修关键问题、补文档、部署手册、用户手册、演示案例、打 tag `v1.0.0`。

**交付**：`docs/DEPLOYMENT.md`、`docs/USER_GUIDE.md`、`docs/DEMO.md`、
`docs/RELEASE_NOTES-v1.0.0.md`、`docs/openapi.json`；平台版本统一为 `1.0.0`
（`APP_VERSION`、`frontend/package.json`、镜像 tag）；仓库 tag `v1.0.0`。
全量 `scripts/check.ps1` 31 步通过、`scripts/test.ps1` 182 passed、`alembic check` 无漂移。

---

## 最终验收指标

| 指标 | 目标 | 状态 |
|---|---|---|
| 平台部署 | 一键 `docker compose up` | ✅ 一键启动；独立栈干净安装验收通过（Day 29） |
| AI 引擎 | ≥ 2 个模型供应商 | ✅ A6API / Loctek（含 deepseek-flash、gpt-6-sol、glm-5.3-flash） |
| Agent | ≥ 4 类基础 Agent | ✅ planner/architect/coder/tester |
| Skill | 可导入、管理、绑定 | ✅ 团队 Skill + 项目绑定 + 版本固定（Day 25） |
| 自动开发 | ≥ 2 个真实案例端到端 | ✅ Day19/24/25/29 多次真实生产跑通 |
| 自动测试 | 能反馈失败并触发修复 | ✅ dev runner test→fix→retest |
| 应用部署 | 能生成并启动 Docker 应用 | ✅ 构建 + 部署 + Traefik 路由 + 资源限制 |
| 版本管理 | 支持 Git 版本与回滚 | ✅ 工作区 Git + 部署回滚 + 平台 tag `v1.0.0`；应用级 Release 后续 |
| 团队协作 | 多成员 + 权限隔离 | ✅ 四级角色 + 项目成员白名单（Day 20） |
| 运行监控 | 可查看日志与运行状态 | ✅ 容器日志/CPU/内存 + Prometheus `/metrics`（Day 21） |
| 多语言 | 管理界面 zh-CN/en/vi 三语完整，无硬编码文案 | ✅ 842 key 三语一致；模板应用内置 i18n |
| 应用使用分析 | 每个已发布应用有访问人数、资源消耗、可解释的潜力评分 | ✅ PV/UV/错误率/P95/资源/成本 + 评分因子 |
| 运营看板 | 团队总览可按潜力排序，能展开评分因子并导出 | ✅ `/analytics` + CSV（Day 24） |

> 以上是目标值，不是保证。每天按 ROADMAP 收敛，P0 优先，P1 尽量，P2 延后。

---

## 风险登记（滚动更新）

| 风险 | 状态 | 当前措施 |
|---|---|---|
| Agent 任务失控 | 待验证 | 步数/token/超时预算护栏（Day 8 落地） |
| 多 Agent 代码冲突 | 待验证 | 独立 worktree + 分支 + 受控合并 |
| AI 输出不稳定 | 待验证 | 测试驱动 + 固定验收标准 |
| Docker 安全风险 | 已缓解 | deploy-service 独占 socket（架构已定） |
| 任务执行中断 | 待验证 | 状态持久化 + 孤儿恢复（Day 27） |
| 三语译文漂移 | 进行中 | key 集合一致性检查进 CI；越南语需母语/翻译工具逐条过一遍（Day 2 起持续） |
| 生成应用语言化成本 | 待验证 | 模板内置 i18n 脚手架，Coder 只填 key 不重造轮子（Day 22） |
| 使用统计口径被误读 | 待验证 | UI 强制标注「UV 为近似值」；数据不足时输出 insufficient_data（ADR-016） |
| Traefik 日志解析失效 | 待验证 | 升级大版本前回归解析器；解析失败率 > 1% 触发告警（Day 28） |
| 范围膨胀 | 进行中 | P0 优先，P2 明确延后 |
