# MODULES — 12 个模块的边界契约

> 上游：`ARCHITECTURE.md` §4（分层与依赖规则）。本文档定义**每个模块拥有什么、能对外提供什么、
> 允许依赖谁**。任何跨模块调用都必须能在这里找到依据；找不到依据 = 越界调用。
>
> **变更记录**：M11 于 Day 1 下午追加（ADR-016，需求方要求「每个发布的应用都要有使用统计与潜力判断」）。
> M01/M02 因此各加一个 `locale` 列（ADR-015，三语）。M12 于 Day 19 追加（ADR-035），
> 只做编排，不拥有业务表以外的能力。

## 0. 总览

| ID | 模块 | 阶段 | 拥有表（前缀） | 对外提供 | 依赖 |
|---|---|---|---|---|---|
| M01 | 用户与组织管理 | Phase 1 | `m01_*` | 身份、团队、成员、角色、权限判定 | — |
| M02 | 项目管理中心 | Phase 1 | `m02_*` | 项目 CRUD、项目配置、需求版本 | M01 |
| M03 | Agent 引擎 | Phase 2 | `m03_*` | Agent 定义/运行、任务 DAG、调度、状态机 | M01 M02 M04 M05 |
| M04 | 模型管理中心 | Phase 2 | `m04_*` | Provider/模型配置、路由、用量记账 | M01 |
| M05 | Skill 中心 | Phase 2 | `m05_*` | Skill 导入/版本/绑定/解析 | M01 |
| M06 | 开发工作区 | Phase 2–3 | `m06_*` | 工作区、文件读写、Git 操作、沙箱会话 | M01 M02 |
| M07 | 自动化测试中心 | Phase 3 | `m07_*` | 测试执行、结果、失败归因、修复任务 | M02 M03 M06 |
| M08 | 应用发布中心 | Phase 3 | `m08_*` | 镜像、部署、发布、回滚 | M02 M06 M07 |
| M09 | 运行管理中心 | Phase 3 | `m09_*` | 容器状态、日志、资源指标、异常检测 | M08 |
| M10 | 模板与应用市场 | Phase 4 | `m10_*` | 模板、应用展示、克隆、共享 | M01 M02 M05 M08 |
| M11 | 应用使用分析与运营 | Phase 3–4 | `m11_*` | 访问统计、资源聚合、潜力评分 | M02 M08 M09（只读） |
| M12 | 生产流水线编排 | Phase 3–4 | `m12_*` | 需求→PRD→任务→开发→测试→构建→部署→验证的编排与审计 | M01 M02 M03 M07 M08 M09 |

**依赖方向铁律**：只允许「右边的依赖左边已存在的」。M03 可以调 M02，M02 不能调 M03。
反向需求用领域事件解决（如 M03 完成后发 `task.succeeded` 事件，而不是 M02 去调 M03）。
M11 是纯消费方：只读 M02/M08/M09 的 service，**任何模块都不得依赖 M11**（市场卡片与运营看板都是 M11 的调用方，不在模块清单里）。

---

## M01 用户与组织管理

**职责**：回答「你是谁、你属于哪个团队、你能做什么」。

**拥有的表**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m01_users` | `id, email(uniq), password_hash, display_name, locale, is_active, last_login_at` | 账号；`locale` 必须存在于 `m01_locales` 且启用（ADR-015） |
| `m01_audit_logs` | `id, team_id, user_id, user_email, action, method, path, status_code, ip, detail(jsonb), created_at` | 审计日志：变更请求中间件自动写；登录显式写；按团队隔离；详见 ADR-041 |
| `m01_teams` | `id, name, slug(uniq), created_by, default_locale, is_active` | 团队 = 租户边界；`default_locale` 覆盖平台默认。计费字段（`plan`）留到 M06 计费需求出现时再加 |
| `m01_team_members` | `team_id, user_id, role(default 'member'), joined_at` | 成员与角色（PK: team_id+user_id） |
| `m01_refresh_tokens` | `id, user_id, family_id, token_hash(uniq), expires_at, revoked_at, replaced_by, user_agent` | 刷新令牌：**存 sha256 不存明文**；同族轮换 + 复用检测（ADR-017） |
| `m01_locales` | `code(BCP-47, PK), native_name, english_name, direction, fallback_code, is_active, sort_order` | **语言注册表**：支持哪些语言由数据决定，代码不写死（ADR-015） |
| `m01_platform_settings` | `key(PK), value(jsonb)` | 平台设置，含 `default_locale` |

**角色**：`owner` > `admin` > `member` > `viewer`（V1.0 固定四级，不开放自定义角色）。

**对外 service 接口**（其他模块唯一可用入口）

```python
# 鉴权（ADR-017）
async def register_user(session, *, email, password, display_name, locale) -> AuthResult
async def login_user(session, *, email, password, ip) -> AuthResult          # 失败计数在 Redis
async def refresh_tokens(session, *, refresh_token) -> AuthTokens            # 轮换，旧令牌立即失效
async def logout(session, *, refresh_token) -> None                          # 撤销整条 family
async def load_user_for_token(session, user_id) -> User
async def load_me(session, *, user_id) -> tuple[User, list[tuple[Team, Role]]]

# 团队与成员
async def create_team(session, principal, *, name, default_locale) -> Team
async def list_teams(session, principal) -> list[tuple[Team, Role]]
async def add_member(session, principal, *, team_id, email, role) -> MemberRow
async def change_role(session, principal, *, team_id, user_id, role) -> MemberRow
async def remove_member(session, principal, *, team_id, user_id) -> None

# 租户校验与权限（其他模块进 service 前必须调用）
def require_permission(principal, permission: str, *, team_id=None, scope="detail") -> Membership
def can(role: Role, permission: str, *, scope="detail") -> bool

# 语言（字段映射的唯一实现处，其他模块不得自己解析 *_i18n）
async def list_locales(active_only: bool = True) -> list[LocaleInfo]
async def assert_locale(code: str) -> str                     # 非法/未启用 → LOCALE_UNSUPPORTED
async def resolve_locale(requested, *, team_id=None, user_id=None) -> str
async def translate(mapping: Mapping[str, str], locale: str, *, key=None) -> str   # 回退链 + [missing:key]
```

**语言数据规则**

- `m01_locales` 是语言清单的**唯一事实来源**：路由前缀、切换器、校验、生成的词典全部由它驱动。
  新增语言 = 插一行 + 一份 `messages/<code>.json`，**不改代码、不改表结构**。
- 可翻译文本存 `*_i18n jsonb`（`{"zh-CN":"…","en":"…"}`），禁止 `name_en`/`name_vi` 多列。
- 回退链：请求 locale → 项目 locale → 团队默认 → 平台默认 → 映射中任意非空 → `[missing:key]`。
  只允许 M01 实现这一套逻辑，避免各模块各写一份 fallback。

**权限字符串**：`<resource>:<action>`，例：`project:read`、`project:write`、`deploy:execute`、
`model:admin`、`skill:write`。判定函数只在 M01（实现落在 `backend/app/core/rbac.py` + `roles.py`），
其他模块调用 `require_permission(principal, "project:write")`。

矩阵（8 项，见 `API_CONVENTIONS.md` §9）：`project:read` 全员；`project:write` owner/admin/member；
`deploy:execute`、`model:admin`、`analytics:export`、`team:manage` 仅 owner/admin；
`skill:write`、`analytics:read` 含 member；`analytics:read` 对 viewer 只给 summary。
**非成员一律 404**（`NotFound`），成员但权限不足才 403。

**验收**：两个团队的数据互不可见（跨团队访问返回 404 而非 403，避免泄露存在性）。

---

## M02 项目管理中心

**职责**：项目是**一切资源的归属容器**（任务、Skill 绑定、工作区、部署都挂在 project 下）。

**拥有的表**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m02_projects` | `id, team_id, name, slug, description, locale, locales(jsonb), status, tech_stack(jsonb), git_url, created_by, deleted_at` | 项目主表；`locale` 决定 PRD/注释语言，`locales` 是**生成应用要产出的语言列表**（ADR-015） |
| `m02_project_requirements` | `id, project_id, version, raw_text, prd(jsonb), source, created_by` | 需求与 PRD，**只追加不改写**（迭代靠新版本） |
| `m02_project_configs` | `id, project_id, key, value(jsonb)` | 项目级配置（模型、Skill、构建参数） |
| `m02_project_members` | `project_id, user_id, role, added_by, created_at` | 项目成员白名单（ADR-036）；有行后名单外 404，`editor`/`viewer` 只收窄 |

**状态**：`draft → active → archived`，允许 `draft→archived` 与 `archived→active`（恢复）；`archived→draft` 非法。
`archived` 对**写操作**一律 409 `PROJECT_ARCHIVED`（改名称、追加需求、改配置都拒绝）。

**对外接口**（`backend/app/modules/m02_projects/service/project_service.py`）

```python
async def active_team(principal: Principal) -> UUID                       # 无团队 → TEAM_REQUIRED
async def list_projects(principal, *, status=None, query=None) -> list[Project]
async def get_project(principal, project_id) -> Project
async def create_project(principal, payload: ProjectCreateIn) -> Project
async def update_project(principal, project_id, payload: ProjectPatchIn) -> Project
async def archive_project(principal, project_id) -> Project
async def delete_project(principal, project_id) -> None                   # 软删除，team:manage
async def list_requirements(principal, project_id) -> list[Requirement]   # 版本倒序
async def latest_requirement(principal, project_id) -> Requirement | None
async def append_requirement(principal, project_id, payload) -> Requirement
async def get_configs(principal, project_id) -> dict[str, Any]
async def patch_configs(principal, project_id, values: dict) -> dict[str, Any]  # value=null 删除键
async def assert_project_in_team(session, project_id, team_id) -> None    # 供 M03/M06/M08/M11
async def list_project_members(principal, project_id) -> list[...]
async def add_project_member(principal, project_id, payload) -> ...
async def update_project_member(principal, project_id, user_id, role) -> ...
async def remove_project_member(principal, project_id, user_id) -> None  # team:manage
```

**项目白名单（Day 20，ADR-036）**：判权统一走
`project_access.require_project_permission(session, principal, project_id, permission)`：
团队矩阵 → 项目加载 → owner/admin 旁路 → 无成员行放行 → 名单外 404 → 项目角色上限。
`editor` cap = `{project:read, project:write}`，`viewer` cap = `{project:read}`。

**关键规则**

- 团队来自 `Principal.active_team_id`，路由**不接收 `team_id`**；仓储层只有
  `get(project_id, team_id)` 一个签名 —— 另一个团队的项目返回 404 `PROJECT_NOT_FOUND`（不是 403）。
- `slug` 在团队内唯一（**部分唯一索引 `WHERE deleted_at IS NULL`**）：删除后名字可复用；
  创建时由名称生成 ascii slug + `-<4hex>`，冲突重试 5 次。
- 需求只追加：`version = 当前条数 + 1`；`raw_text` 存用户原话（1–20000 字），`prd` 由 Day 6 的 Planner 填。
- 创建时带 `requirement` 等价于「建项目 + 追加 v1」，且草稿期落需求自动转 `active`。
- `tech_stack` 白名单 5 键（`frontend/backend/database/runtime/notes`），未知键 422。
- `locales` 为空时回退 `[locale]`；每个语言都过 `assert_locale`（422 `LOCALE_UNSUPPORTED`）。
- 删除是软删除且用 `team:manage`（V1.0 无 `project:delete`，破坏性操作提到管理员级）；
  归档/恢复/改状态走 PATCH，非法流转 422 并在 `details` 带 `from/to`。

**验收（Day 4）**：两团队互不可见；归档后写操作全部 409；需求 v1→v2 历史可回看；
`scripts/check-project.ps1` 覆盖 16 组断言。

---

## M03 Agent 引擎（系统心脏）

**职责**：把「一个需求」变成「一串按依赖执行、可恢复、可审计的 Agent 运行」。

**Day 7 已落地的表（Agent 定义与执行）**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m03_agents` | `id, team_id, name(64), role, description, provider_id, model(128), current_version, enabled, created_by` + `uq(team_id,name)` | 身份与当前版本号；`role ∈ planner/architect/coder/tester/custom` |
| `m03_agent_versions` | `id, agent_id, version, system_prompt(text), output_schema(jsonb), temperature, max_tokens, max_steps, skills(jsonb), tools(jsonb)` + `uq(agent_id,version)` | 行为字段快照，**只追加不改写** |
| `m03_agent_runs` | `id, team_id, agent_id, agent_version, project_id, status(ok\|error), input(jsonb), output(jsonb), prompt/completion/total_tokens, latency_ms, error_code, error_message, created_at` | 每次执行一行（含失败），前端可视化数据源 |

> 不用 `current_version_id` 外键：循环外键会让建表顺序与删除语义复杂化，整数版本号 + 唯一约束等价。
> 行为字段（prompt/schema/温度/上限/tools/skills）变化才追加版本；改名、换供应商、启停不产生版本。

**Day 11 工具调用（ADR-027）**

- 注册表在 `app/core/tool_runtime.py`（`ToolContext` / `ToolOutcome` / `ToolSpec` / `execute_tool`），
  实现由 M06 的 `workspace_tools.py` 提供，`app.main` 装配；M03 只 import core（契约
  `m03-does-not-depend-on-workspace` 保持 15 kept）。
- 循环：每轮 `provider_service.complete(..., tools=specs.schema())`；有 `tool_calls` 就逐个执行、
  把结果以 `role=tool` 回填，再进下一轮；无工具调用即结束。上限是版本快照里的 `max_steps`。
- 失败语义：无项目 → 422 `AGENT_PROJECT_REQUIRED`；未注册工具 → 422 `AGENT_TOOL_UNKNOWN`；
  超步数 → 422 `AGENT_STEPS_EXCEEDED`；单次工具的可预期失败（路径越界、命令被拒、参数不是
  JSON）转成 `ToolOutcome(ok=False)` 回给模型自纠，不把整次运行判失败。
- 审计表 `m03_agent_tool_calls`（迁移 0010）：`id, run_id, team_id, step, tool, arguments(jsonb),
  status(ok|error|denied), exit_code, duration_ms, output_preview(4000), error_code, created_at`，
  索引 `(run_id, step)`、`(team_id, created_at)`；同一份快照也随 `RunOut.tool_calls` 返回。

**Day 12 开发流水线（ADR-028，`dev_service.py` / `dev_runner.py`）**

固定四阶段 `plan → design → code → test → (fix → test)* → tester → summary`，四类 Agent 缺一不可：

| 表 | 关键列 | 说明 |
|---|---|---|
| `m03_dev_runs` | `id, team_id, project_id, requirement(10–20000), requirement_id, base_commit, skill_snapshot(jsonb), incremental, status, stage, round(≥0), max_fix_rounds(0–3), agent_snapshot(jsonb), output(jsonb), test_exit_code, total_tokens, error_*, created_by, started_at, finished_at` | `status ∈ pending/running/succeeded/failed/cancelled`；索引 `(team_id, created_at)`、`(project_id, created_at)` |
| `m03_dev_steps` | `id, run_id, stage, round, agent_id/agent_name/agent_version, status, input_text, output(jsonb), tokens, latency_ms, started_at, finished_at, error_*` | 每阶段先写 `running` 再回填结果，前端时间线直接读 |

```python
async def create_dev_run(principal, session, payload) -> DevRunOut      # project:write，同项目并发 409
async def list_dev_runs(principal, session, *, project_id=None, limit=50) -> list[DevRunOut]
async def get_dev_run(principal, session, run_id) -> DevRunOut          # 跨团队 404
async def cancel_dev_run(principal, session, run_id) -> DevRunOut       # 仅 pending/running
def schedule(run_id) -> None                                            # 后台串行执行
```

- **测试由平台执行**：`python -m unittest discover -v` 通过 `core.tool_runtime.execute_tool`
  调 M06 的 `run_command`（沙箱白名单），以真实 `exit_code` 写 `test_exit_code`；Tester Agent
  只做「读测试输出 + 代码 diff → 缺陷归因」。这样判定与模型无关，事后可复核。
- 修复轮：测试失败时把失败输出交给 Coder，`round` 递增，最多 `max_fix_rounds` 轮；
  仍失败则整个运行 `failed`，保留最后一次测试输出。
- 为什么复用 Agent 的 `execute_agent` 而不是另写模型调用：Agent 版本快照、Skill 注入、
  工具循环、用量计费都只在一处，流水线只负责阶段编排。
- 为什么并发是 1、且同项目互斥：两个运行同时改同一工作区会产生互相覆盖的「幽灵改动」，
  且模型调用成本不可控；串行 + 409 让用户明确排队。

**Day 9 已落地的表（通用任务编排，ADR-024）**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m03_task_graphs` | `id, team_id, project_id, name(120), status, input_text, output(jsonb), error_code, error_message, max_attempts(1–5), max_parallelism(1–8), step_timeout_seconds(30–3600), created_by, started_at, finished_at` | 一张图 = 一次编排；`status ∈ pending/running/paused/succeeded/failed/cancelled` |
| `m03_task_nodes` | `id, graph_id, node_key(64), name, agent_id, agent_name, role, agent_version, model, status, attempts, input_text, output(jsonb), tokens, latency_ms, error_*, started_at, finished_at` + `uq(graph_id,node_key)` | 节点用**稳定键**而非序号；存 Agent 快照 |
| `m03_task_edges` | `graph_id, from_node_id, to_node_id` + `uq(from_node_id,to_node_id)` | **to 依赖 from**；建图时 Kahn 判环 |
| `m03_task_events` | `id(bigserial), graph_id, node_id, kind, from_status, to_status, detail(jsonb), created_at` | 状态审计，只追加（Day 24 时间轴数据源） |

> 为什么用 `node_key` + 边表而不是 `seq`：菱形结构（architect 与 coder 并行、tester 等两者）用序号表达不了「等两个前驱」。
> 四角色流水线退化为「线性 DAG 模板」；Day 8 的数据由迁移 0008 搬入（`step_<n>` 连成链），旧两表已删除。
> 工具循环的审计表在 Day 11 落地为 `m03_agent_tool_calls`（见下）。

**内置四类 Agent**

| Role | 输入 | 输出 |
|---|---|---|
| `planner` | 原始需求 | PRD（功能点、角色、数据实体、验收标准） |
| `architect` | PRD | 技术方案（技术栈、目录结构、数据模型、接口清单） |
| `coder` | 子任务 + 技术方案 + Skill | 代码变更（文件级 patch） |
| `tester` | 代码 + 测试命令 | 测试结果 + 失败归因 + 修复建议 |

**对外接口（Day 7 已实现的签名）**

```python
async def list_agents(principal, session) -> list[Agent]
async def get_agent(principal, session, agent_id: UUID) -> Agent
async def create_agent(principal, session, payload: AgentCreateIn) -> Agent
async def update_agent(principal, session, agent_id: UUID, payload: AgentPatchIn) -> Agent
async def delete_agent(principal, session, agent_id: UUID) -> None
async def list_versions(principal, session, agent_id: UUID) -> list[AgentVersion]
async def run_agent(principal, session, agent_id: UUID, payload: RunIn) -> AgentRun
async def list_runs(principal, session, agent_id: UUID, limit: int) -> list[AgentRun]
async def list_tools(principal) -> list[ToolOut]        # Day 11：可用工具（project:read）
```

Task 相关：`run_agent` 之上的编排在 Day 9 落地为 `graph_service`（见下）。

**对外接口（Day 9 已实现，`backend/app/modules/m03_agents/service/graph_service.py`）**

```python
async def list_graphs(principal, session, *, status: str | None = None, limit: int = 50) -> list[GraphOut]
async def get_graph(principal, session, graph_id: UUID) -> GraphOut
async def create_graph(principal, session, payload: GraphCreateIn) -> GraphOut          # 202 + 后台执行
async def create_from_template(principal, session, payload: GraphFromTemplateIn) -> GraphOut
async def pause_graph(principal, session, graph_id: UUID) -> GraphOut
async def resume_graph(principal, session, graph_id: UUID) -> GraphOut
async def cancel_graph(principal, session, graph_id: UUID) -> GraphOut
async def retry_node(principal, session, graph_id: UUID, node_id: UUID) -> GraphOut
async def delete_graph(principal, session, graph_id: UUID) -> None
```

执行器 `service/graph_runner.py`：`schedule(graph_id) / run_graph(graph_id) / recover()`。

**关键规则**

- **运行时锁版本**：`run_agent` 先取快照（agent id/name/model/provider/version），执行期间改 Agent 不影响本次；`agent_version` 写进运行行。
- 模板（planner/architect/coder/tester）是**只读常量**，不预置数据 —— 模板要引用团队各自的供应商与模型。
- `output_schema` 非空时要求「只输出 JSON」，平台去围栏后解析；解析失败 → 422 `AGENT_OUTPUT_INVALID`；
  `finish_reason=length` 单独归因并提示调大 `max_tokens`（推理模型很常见）。
- 每次执行都计入 M04 用量（失败记 `status=error`，token 记 0），并写 `m03_agent_runs`。
- **编排异步**：`POST /graphs` 返回 202 与初始快照，执行在后台 `asyncio` 任务里；前端 4 秒轮询详情。
- **依赖就绪**=所有前驱 `succeeded`；前驱失败 → 该节点永不就绪，整图 `GRAPH_BLOCKED` 失败并指明被阻塞节点。
- 节点失败按 `max_attempts` 重试（退避 2s/5s/10s）；`retry_node` 只重跑失败节点，已成功节点不重跑。
- 单节点超时 `step_timeout_seconds`（30–3600，默认 600）归因 `STEP_TIMEOUT`（504），与模型报错区分。
- 暂停在节点边界生效、取消不打断在跑的模型调用；建图时 Kahn 判环，环上节点随 422 返回。
- 后端重启时 `running/paused/pending` 的图标记 `failed(GRAPH_INTERRUPTED)`，V1.0 不自动续跑（避免双倍计费）。
- 推理模型「只有 reasoning_content」由 M04 `complete()` 做一次预算翻倍重试（上限 8192），编排层不必重复处理。
- 权限：管理 `model:admin`、执行 `project:write`、读 `project:read`；跨团队一律 404。

**状态机**：见 `ARCHITECTURE.md` §5.2 与 ADR-024。**所有状态变更必须走 `graph_service` 的动作函数**，禁止直接 UPDATE。

**预算护栏**：`max_steps=30 / max_tokens=200k / timeout=900s`，超限 → `AGENT_BUDGET_EXCEEDED`。

---

## M04 模型管理中心

**职责**：屏蔽供应商差异，统一计量。

**拥有的表**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m04_providers` | `id, team_id, name(64), kind, base_url, resolve_ips, api_key_cipher, api_key_last4, models(jsonb), enabled, created_by` + `uq(team_id,name)` | 供应商 + 加密后的密钥；`models` 存 `[{id, display_name, context_window, input_usd_per_1m, output_usd_per_1m}]`，价格随模型走（Day 21）；`resolve_ips` 可选固定地址（域名 DNS 不可靠时跳过解析） |
| `m04_usage_events` | `id(bigserial), team_id, provider_id, project_id?, agent_id?, agent_name?, model, prompt_tokens, completion_tokens, total_tokens, latency_ms, status(ok\|error), error_code, cost_usd, created_at` | 用量流水（只追加，含失败）；`cost_usd` 是调用时的价格快照，`agent_id/agent_name` 是归因快照（无外键） |

> Day 21 起价格字段与 `cost_usd` 已落地（迁移 0020，ADR-037）。不建独立模型/价格表：
> 供应商的模型清单本就随供应商变，价格与模型同生命周期；改价只影响之后的调用。

**对外接口**

```python
async def list_providers(principal, session) -> list[ProviderOut]
async def get_provider(principal, provider_id, session) -> ProviderOut
async def create_provider(principal, payload, session) -> ProviderOut
async def update_provider(principal, provider_id, patch, session) -> ProviderOut
async def delete_provider(principal, provider_id, session) -> None
async def test_provider(principal, provider_id, request, session) -> ProviderTestOut
async def chat(principal, provider_id, request, session) -> ChatOut
async def usage_summary(principal, *, since_hours, provider_id=None, project_id=None, session) -> dict
async def list_events(principal, *, since_hours, provider_id=None, project_id=None,
                      model=None, status=None, limit=50, offset=0) -> UsageEventListOut
async def project_cost(*, team_id, project_id, since_hours) -> dict          # 内部，调用方判权
async def metrics_by_model(hours=24) -> list[dict]                           # Prometheus 抓取
```

**关键规则**
- Key 出参只有 `api_key_last4`（形如 `****UHcy`）；响应体、日志、异常消息都不含明文。
- 加密：AES-256-GCM，根密钥 = `SECRET_KEY` 经 HKDF-SHA256 派生，密文 `v1.<nonce>.<ct>`；换 `SECRET_KEY` 等于所有 Key 作废。
- 连接测试用 `200 + {ok, message}` 表达「失败」，不抛 502 —— 这是查询诊断，不是写操作。
- 每次调用（成功或失败）都写一行 `m04_usage_events`；失败 `status=error`、token 记 0。
- 计量以上游 `usage` 为准；上游缺失才按 `len/4` 估算并标记。
- 上游域名解析出多个 IP 时逐个尝试（TLS 仍按 hostname 校验）；只对连接级错误换 IP，HTTP 4xx 不重试。
- 推理模型（思考模式）在 `max_tokens` 过小时只返回 `reasoning_content`，适配器转成明确错误而不是空串。
- 成本 `(prompt × 输入单价 + completion × 输出单价) / 1e6`，保留 6 位小数；单价 0 表示未计价，不猜价格。
- 按 Agent 聚合读事件里的 `agent_id/agent_name` 快照；Agent 删除/改名不影响历史账单。
- `agent_id` 不建外键：M04 不反向依赖 M03（分层契约）。

**Day 6 验收（已通过）**：A6API（`gpt-6-sol`）与 Loctek（`glm-5.3-flash`）两家 `test → ok`、`chat → "pong"`；
用量分别 3473 / 68 token；库内 `api_key_cipher` 全为 `v1.` 前缀且 `like '%sk-%'` 计数为 0；
`scripts/check-models.ps1` 24 组断言通过。

---

## M05 Skill 中心

**职责**：可移植的能力包（`SKILL.md` + 资源），让 Agent 懂特定领域规范。

**拥有的表**（Day 10 实际实现，ADR-025）

| 表 | 关键列 | 说明 |
|---|---|---|
| `m05_skills` | `id, team_id, slug(uniq/team), name, category, description, enabled, current_version, created_by, created_at, updated_at` |
| `m05_project_skills` | `id, project_id, skill_id, pinned_version(nullable), enabled, created_by, created_at, updated_at` | 唯一 `(project_id, skill_id)`；`pinned_version` 为空时用 Skill 当前版本；解析结果写入 `DevRun.skill_snapshot` | Skill 身份；`slug` 即 SKILL.md 的 `key`，Agent 绑定用它 |
| `m05_skill_versions` | `id, skill_id, version(int, uniq/skill), manifest(jsonb), content(text), checksum(uniq/skill), created_by, created_at` | 不可变版本快照；`manifest` 是 front-matter 解析结果，`checksum=sha256(原文)` |

原计划的 `name_i18n/description_i18n`、`deleted_at` 与 `m05_project_skills` 在 Day 10 **未实现**：

- Skill 文案属于「内容」而非界面，强行多语言会让「同一 key 的不同语言算不算同一版本」无法回答；
- 停用（`enabled=false`）已覆盖「不想再用」且不会让 Agent 绑定悬空，故不做删除；
- 项目级绑定需要先定「项目覆盖 Agent」的优先级规则，留到有真实用例时再加。

**对外接口**（`backend/app/modules/m05_skills/service/skill_service.py`）

```python
async def list_skills(session, *, team_id, category=None, enabled=None, q=None, limit=100) -> SkillListOut
async def get_skill(session, *, team_id, skill_id) -> SkillOut
async def validate_content(content: str) -> SkillValidateOut              # 只解析，不落库
async def import_skill(session, *, team_id, user_id, content, enabled=True) -> SkillOut
async def publish_version(session, *, team_id, user_id, skill_id, content) -> SkillVersionDetailOut
async def set_enabled(session, *, team_id, skill_id, enabled) -> SkillOut
async def resolve_for_run(session, *, team_id, slugs) -> BindingResolution  # 缺失 fail-closed、停用跳过
async def assert_bindable(session, *, team_id, slugs) -> None               # 绑定时的存在性 + 预算校验
def render_prompt(items: list[ResolvedSkill]) -> str                       # Agent 注入用
```

**规则**

1. **版本不可变**：编辑 = 发布新版本（`max+1`），同一 Skill 内 semver 与 checksum 都不能重复。
2. **key 稳定**：Agent 绑定 `slug`；改展示名（name/category/description）不产生新版本，只有内容/启停走接口。
3. **绑定在 Agent 版本上**：`m03_agent_versions.skills` 存 slug 列表；缺失 → 422 `VALIDATION_FAILED`
   （`details.missing_skills`），运行时缺失 → 409 `SKILL_UNAVAILABLE`。
4. **注入有预算**：正文合计上限 16000 字符（`MAX_AGENT_SKILL_CHARS`），超限拒绝；停用的 Skill 不注入，
   但运行快照里保留 `enabled=false, injected=false`。
5. **审计**：每次运行把 Skill 快照写进 `m03_agent_runs.input.skills`，事后改 Skill 不影响历史解释。

---

## M06 开发工作区

**职责**：AI 真正动手改代码的地方 —— 文件系统 + Git + 沙箱。

**拥有的表**：Day 5 **无表**。工作区位置由 `team.slug + project.slug` 推导
（`/workspaces/<team>/<project>`，命名卷 `aif-workspaces`，backend 与 sandbox 共享），
不落库是刻意的：路径可重现，项目改名不需要迁移数据。
`m06_workspaces` / `m06_file_changes` / `m06_sandbox_sessions` 推迟到需要「多分支并行工作区」
「变更集回放」「沙箱会话审计」时再加（见 ADR-019 被否方案）。

**对外接口**（Day 5 实际实现，`backend/app/modules/m06_workspace/service/workspace_service.py`）

```python
async def ensure_workspace(session, principal, project_id) -> WorkspaceOut        # 幂等初始化
async def get_workspace(session, principal, project_id) -> WorkspaceOut
async def list_tree(session, principal, project_id, path="") -> TreeOut           # 递归 + 深度/条目上限
async def read_file(session, principal, project_id, path) -> FileOut              # O_NOFOLLOW，≤1MB
async def write_file(session, principal, project_id, path, content, commit_message=None)
async def delete_file(session, principal, project_id, path) -> None
async def git_status(session, principal, project_id) -> GitStatusOut
async def git_diff(session, principal, project_id, path="") -> GitDiffOut          # Day 13：未提交 diff，未跟踪合成
async def git_log(session, principal, project_id, limit=20) -> GitLogOut
async def commit(session, principal, project_id, message) -> CommitOut           # 无变更 → 422
async def exec_command(session, principal, project_id, argv, timeout_seconds=30, env=None) -> ExecOut
```

**Day 13 新增：Git diff 查询**（`GET /projects/{id}/workspace/git/diff?path=`）

- 实时计算 `git diff --no-color HEAD`（不落表），上限 200,000 字符，超出标记 `truncated`；
- `path` 为空 = 整个工作区；否则只算该文件/目录，越界仍 400 `WORKSPACE_PATH_ESCAPE`；
- 未跟踪文件在 `git diff` 中为空：接口补合成 diff（`new file mode` + 全部 `+` 行），
  全量模式最多补 50 个未跟踪文件；
- 前端工作区页面据此提供「编辑 / 保存 / 查看 diff / 新建文件」，保存复用 `PUT /workspace/file`。

**Day 11 新增：Agent 工具**（`backend/app/modules/m06_workspace/service/workspace_tools.py`）

| 工具 | 参数 | 说明 |
|---|---|---|
| `read_file` | `path` | 返回文件文本，超 20000 字符截断并提示 |
| `write_file` | `path, content` | 创建/覆盖（父目录自动建），≤1MB |
| `list_dir` | `path?` | 目录列表，每个子项标注 file/dir，最多 200 项 |
| `run_command` | `argv[], timeout_seconds?` | 走沙箱白名单，输出合并截断到 8000 字符 |
| `git_status` | — | 分支、ahead/behind、变更条目 |
| `git_diff` | `path?, staged?` | 工作区或暂存区 diff，≤8000 字符 |
| `git_commit` | `message` | add -A + commit，返回提交号与变更统计 |

规则与 M06 既有约束完全一致（路径越界、归档项目、沙箱拒绝都直接复用错误码）；
工具只注册一次，`register_workspace_tools()` 由 `app.main` 调用。

**规则**
1. 相对路径经 `normalize_relative` + `resolve_in_workspace`（realpath 必须在根内）；`..`/绝对路径/`.git/` → 400。
2. 命令在 **独立 sandbox 容器**执行（`SANDBOX_URL`），backend **不持有 docker.sock**、不本地 `subprocess`。
3. 白名单 24 个命令，无 `sh/bash`；`git` 另禁网络与仓库外操作（`push/fetch/clone/remote/-c/--exec-path/...`）。
4. 限额：timeout ≤120s、argv ≤64、stdout/stderr 各 256KB、env 仅 10 个白名单键、读写 1MB/2MB。
5. 沙箱不可达 → 503 `SANDBOX_UNAVAILABLE`，不降级。
6. 归档项目写/exec → 409 `PROJECT_ARCHIVED`；权限 `project:read` / `project:write`。

---

## M07 自动化测试中心

**职责**：独立记录「项目当前代码能不能过测试」——运行、用例解析、失败归因、历史趋势；
不重复实现执行器，也不接管修复（修复仍由 M03 开发流水线负责）。见 ADR-030。

**拥有的表**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m07_test_runs` | `id, team_id, project_id, status(pending/running/passed/failed/error/cancelled), command, total/passed/failed/errors/skipped, duration_ms, exit_code, output, error_code, created_by, started_at, finished_at` | 一次运行；`output` 是原始输出的唯一事实（≤ 200,000 字符） |
| `m07_test_cases` | `id, run_id, name, status, duration_ms, message, traceback, file_path, line_no, kind, created_at` | 解析出的单条用例；`kind` 是启发式归因 |

> 原计划中的 `m07_fix_attempts` 没有落地：Day 12 的 `DEV_RUN` 已经承担「失败 → 修复 → 复测」，
> 再建一张修复表会形成两套互相竞争的状态机。M07 只提供失败清单与归因，供流水线与后续审批消费。

**对外接口**

```python
async def start_run(session, principal, project_id) -> TestRunOut        # 202，后台执行
async def list_runs(session, principal, project_id, *, limit=20) -> TestRunListOut
async def get_run(session, principal, run_id) -> TestRunOut
async def summary(session, principal, project_id, *, limit=20) -> TestSummaryOut
def parse_test_output(text: str, *, root: str | None = None) -> ParsedRun  # 纯函数，可重放
```

**规则**

1. 命令固定为 `python -m unittest discover -v`，cwd 为项目工作区根；沙箱白名单内执行，超时 120 秒。
2. 状态由「退出码 + 计数」判定：`total == 0` → `error`；退出码 0 且无失败/错误 → `passed`；
   有失败/错误 → `failed`；其余 → `error`。不接受模型判断通过与否。
3. 用例是派生视图：解析失败不影响运行记录落库；解析规则升级后可重放历史 `output`。
4. 失败归因只用于排序与提示，不参与通过判定；不确定落到 `unknown`。
5. 同一项目允许并行运行（最多 2 个），但写库与沙箱执行互不共享状态；跨团队一律 404。
6. `output` 会随运行次数增长，后续需要保留策略（单项目保留最近 N 次）。
7. **Day 27**：启动时 `dev_runner.recover()` 把 `pending/running` 运行与运行中步骤标为
   `DEV_RUN_INTERRUPTED`；`POST /dev-runs/{id}/retry` 用原参数新建运行，不原地改历史。

---

## M08 应用发布中心

**职责**：代码 → 镜像 → 容器 → 可访问 URL。

**拥有的表**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m08_images` | `id, project_id, version, tag, commit_sha, dockerfile, status, build_log, image_id, size_bytes, duration_ms, error_code, finished_at` | 镜像构建（Day 15 已落地） |
| `m08_deploy_targets` | `id, project_id, kind(traefik|port), app_host, port, image_ref, env(jsonb), enabled, last_deployment_id, last_deployed_at` | 项目部署目标；域名与端口全局唯一（Day 16） |
| `m08_deployments` | `id, target_id, project_id, revision, image_ref, container_name, port, url, status, log, error_code, rolled_back_from, started_at, finished_at` | 每次上线一条，`revision` 按项目自增；回滚也新建一条并记录来源（Day 16/18） |

> `m08_releases`（Git tag / Release 记录）按 `docs/DECISIONS-2026-12-04.md` 推迟到 Day 30 前，
> Day 18 不建表、不实现开发版/发布版区分。

**对外接口（Day 15 构建 / Day 16 部署 / Day 18 回滚）**

```python
async def dockerfile_preview(session, principal, project_id) -> DockerfilePreviewOut
async def start_build(principal, session, project_id) -> BuildImageOut      # 202，后台执行
async def list_builds(principal, session, project_id, *, limit=50) -> BuildListOut
async def get_build(principal, session, build_id) -> BuildImageOut

async def get_target(principal, session, project_id) -> DeployTargetOut | None
async def upsert_target(principal, session, project_id, payload) -> DeployTargetOut
async def plan(principal, session, project_id) -> DeployPlanOut
async def deploy(principal, session, project_id, payload) -> DeploymentOut   # 202，后台执行
async def stop_deployment(principal, session, deployment_id) -> DeploymentOut
async def start_deployment(principal, session, deployment_id) -> DeploymentOut
async def rollback(principal, session, deployment_id) -> DeploymentOut       # 202，用旧镜像新建一条
```

**规则**：
- 所有 docker 操作转调独立 `builder` 容器（`builder/server.py`），本模块不 import docker SDK、
  不挂载 `docker.sock`（可 grep 校验：`backend/app/modules/m08_*` 下不得出现 `docker.from_env`）。
- 构建上下文只能是 `/workspaces` 下项目根目录，tag 固定 `aifactory/apps/<slug>:v<N>`，
  `version` 按项目单调递增，`commit_sha` 只作回溯标识，不参与版本冲突判断。
- 工作区已有 `Dockerfile`（或 `docker/Dockerfile`）时以项目为准；否则按技术栈生成并**写回工作区**再构建，
  日志与生成内容都落库，构建可复现。
- 同一项目同一时间只允许一个 pending/building 构建（`BUILD_ACTIVE` 409）；
  后台任务任何异常都必须把状态收敛到 failed，不允许停在 building。
- 基础镜像固定为本地已有 tag（`python:3.12-slim-bookworm` / `node:22-alpine` /
  `nginx:1.27-alpine` / `alpine:3.20`），避免内网镜像源不可用导致构建卡住。
- 部署目标一个项目一条：域名全局唯一，宿主机端口从 14100–16100 分配且首次分配后固定；`host_port` 是宿主机端口，`port` 是容器内 HTTP 端口（默认 8080）；
  只有「本项目成功构建的 tag」能部署（`DEPLOY_IMAGE_MISSING` 422）。
- 部署是异步的：POST 只占位（`pending` + `revision`），builder 启容器，失败也落库；
  重新部署会先停掉上一版容器（单实例），历史记录保留供回滚。
- 回滚复用同一 target/端口，以来源镜像新建 `revision=max+1` 的记录，`rolled_back_from`
  指向来源；不覆盖历史、不新增状态；镜像已被清理时 422（Day 18，ADR-034）。
- 应用容器由 builder 固定注入 `--memory/--memory-swap/--cpus/--pids-limit`（默认 VM 的 85%），
  backend 无法绕过；平台容器用 compose limits，sandbox 保持更严格的 1 GiB/256 进程（Day 18）。
- 部署成功后删除上一版容器与路由；失败时删除半成品并恢复旧容器；每日孤儿巡检按
  `deployed/pending/deploying` 的 keep 清单清理容器与无主路由，镜像不自动 prune（Day 18）。
- Traefik 3.1 的 Docker provider 与 Engine 29 API 不兼容，路由改由 builder 写
  `aif-traefik-dynamic` 卷的 file provider 配置（ADR-032）；backend 仍然不碰 socket。
- **Day 27**：启动时 `pending/deploying` 的部署被标为 `DEPLOY_INTERRUPTED`；这是状态恢复，
  不会自动重新部署，用户按需重试；容器自动重启由 M09 负责。

---

## M09 运行管理中心

**职责**：已部署应用的「现在怎么样」——容器状态、资源采样、日志与异常。

**拥有的表**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m09_container_stats` | `id(bigserial), team_id, project_id, deployment_id, container_name, cpu_pct, mem_mb, net_rx_mb, net_tx_mb, sampled_at` | 采样点，索引 `(deployment_id, sampled_at)` |
| `m09_log_entries` | `id(bigserial), deployment_id, ts, stream(stdout/stderr), message, created_at` | 日志原文（单行 ≤ 8KB，保留 14 天） |

**对外接口（已落地）**

```python
async def overview(principal, session, project_id) -> RuntimeOverviewOut          # 实时状态 + 最新采样 + 异常
async def sample_project(principal, session, project_id) -> RuntimeOverviewOut   # 立即采样（202）
async def recent_stats(principal, session, project_id, *, deployment_id=None, limit=100)
async def logs(principal, session, deployment_id, *, tail=200) -> LogListOut
async def restart(principal, session, deployment_id) -> RuntimeContainerOut
async def container_metrics(session) -> list[str]   # Prometheus 文本，Day 21
```

> `GET /metrics`（根路径，不在 `/api/v1`）由 `app/api/metrics.py` 负责：
> `aif_containers_live`、每个运行中容器的 `aif_container_cpu_percent` / `aif_container_memory_mb`，
> 以及 M04 的近 24h `aif_model_*_total_24h{model}`。`METRICS_ENABLED=false` 时 404。

**关键规则**

1. 数据全部来自 builder（`docker inspect / stats / logs`），backend 仍然不碰 `docker.sock`。
2. 后台 `sampler_loop` 每 30 秒采样所有 `deployed` 容器（`RUNTIME_SAMPLER_ENABLED`），
   单次失败只记日志，不影响主流程。
3. 异常判据：容器未 running、`restart_count > 0`、CPU ≥ 80%、内存 ≥ 512MB；
   阈值当前写在 `runtime_service.evaluate_anomalies`，后续可配置化。
4. 日志「读取即入库」：先落 `m09_log_entries` 再返回最近 500 行；单行超过 8KB 截断。
5. **Day 27 自动重启**：采样器发现 `deployed` 容器状态不是
   `running/restarting/created/paused` 时调用 builder `/containers/restart`；
   同一部署 300 秒内最多一次；`stopped` 是用户意图，不自动拉起。
6. **可观测性**（Day 28）：`/metrics` 暴露容器实时资源与 Traefik 日志容量/解析质量；
   日志轮转由 `scripts/rotate-traefik-log.ps1` 以 copy-truncate 完成，M09 只读指标、不改日志文件。

---

## M10 模板与应用市场

**职责**：让团队不用每次从零开始，并让做好的东西被发现。

**拥有的表**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m10_templates` | `id, team_id, key, name, name_i18n, description_i18n, category, tech_stack(jsonb), repo_ref, skills(jsonb), files(jsonb), is_builtin, created_by` | **只存团队模板**；`files` 是复制时的完整快照；`(team_id,key)` 唯一 |
| `m10_market_apps` | `id, team_id, project_id, deployment_id, title_i18n, summary_i18n, cover_path, visibility(team/private), published_by, published_at, is_active, view_count, install_count` | Day 23 市场条目；标题/简介可多语；`(team_id,project_id)` 唯一 |

**内置三模板**（Day 22，代码常量 `service/catalog.py`，不入库）：
`crud-admin`（CRUD 管理系统）、`data-insight`（数据分析）、`internal-tool`（内部工具）。
每个 8 文件：`app.py`、`requirements.txt`、`README.md`、`farch.template.json`、
`tests/test_app.py`、`i18n/{zh-CN,en,vi}.json`；零第三方依赖，自带 `aif_sid` 与
`/api/beacon`。

**对外接口（已落地）**

```python
async def list_templates(*, principal, session, category=None) -> list[TemplateOut]
async def get_template(*, principal, session, key) -> TemplateDetailOut
async def instantiate(*, principal, session, key, payload) -> TemplateInstantiateOut
async def initialize(*, principal, session, key, project_id) -> TemplateInstantiateOut
async def copy_template(*, principal, session, key, payload) -> TemplateCreateOut
async def list_apps(*, principal, session, query=None, include_inactive=False) -> list[MarketAppOut]
async def get_app(*, principal, session, app_id, count_view=True) -> MarketAppOut
async def publish(*, principal, session, payload) -> MarketAppOut
async def update_app(*, principal, session, app_id, payload) -> MarketAppOut
async def set_active(*, principal, session, app_id, *, active) -> MarketAppOut
async def clone(*, principal, session, app_id, payload) -> MarketCloneOut
```

**规则**

1. 内置模板随代码版本走，团队模板保存快照；升级内置模板不影响已有团队模板。
2. 复制内置模板默认 key 为 `<key>-team`，避免与内置 key 同名后被遮蔽。
3. 实例化复用 M02 建项目、M06 写文件并提交一次 Git；不新建第二套工作区逻辑。
4. Skill 按 slug 查 M05，缺失只报告、不阻断；命中的写入项目配置 `template`。
5. `initialize` 仅允许除 `.gitignore` 外为空的工作区，防覆盖。
6. 模板文件写入失败时项目已创建，可在工作区继续修；不自动删除项目。
7. 市场只存上架元数据，**不计算指标**；本周 UV / 周环比 / 评分由 M11 `/analytics/team`
   提供，前端按 `project_id` 合并（M10 在 M11 左侧，禁止反向依赖）。
8. 上架是 upsert：同一项目在团队内只有一条；未给部署时取最近一条 `deployed`。
9. `private` 条目仅发布者与 owner/admin 可见；其他人列表不出现、详情 404，不泄露存在性。
10. 复制 = 新建项目 + 源工作区文本快照（最多 200 个文件）+ 一次提交 + `install_count+1`；
    不复制部署记录与模型配置。

---

## M11 应用使用分析与运营

**职责**：回答「这个应用有没有人在用、用得多深、值不值得继续投入」。
与 M09 的分界：**M09 看容器活着没有（秒级，几天），M11 看产品有没有价值（日级，长期）**。

**拥有的表**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m11_visit_events` | `id(bigserial), team_id, project_id, deployment_id, ts, method, path, status, duration_ms, bytes_out, ip_hash, ua_family, referer_host, session_id` | 原始事件，**30 天**后清理；索引 `(project_id, ts)`、`(team_id, ts)`、`(ts)` |
| `m11_app_metrics_daily` | `project_id, day, pv, uv, sessions, errors_5xx, p95_ms, bytes_out, cpu_seconds, mem_mb_hours` | PK `(project_id, day)`，永久保留 |
| `m11_app_scorecards` | `project_id, day, score, grade, factors(jsonb), computed_at` | PK `(project_id, day)`，每日一行 |
| `m11_ingest_cursors` | `source(pk), inode, offset, updated_at` | 日志增量位点（防重读/漏读） |
| `m11_project_notes` | `project_id(pk), note, updated_by, updated_at` | 运营备注（Day 18+ 使用） |

**采集管线（asyncio 后台任务，幂等可重跑；不引入 Celery，ADR-033）**

| 任务 | 频率 | 动作 |
|---|---|---|
| `analytics_service.ingest_loop` | 60s | 读 `/traefik-logs/access.log`，按 inode+offset 增量解析 → 批量插入；随后汇总当天 |
| `rollup_day(day)` | 每次采集后 / 手动重算 | 聚合到 `m11_app_metrics_daily`（`ON CONFLICT DO UPDATE`）并写评分卡 |
| `prune` | 每次采集后 | 删除超过 30 天的 `m11_visit_events` |

**对外接口（已落地）**

```python
async def ingest_traefik(session, *, salt: str) -> IngestResult          # 增量解析 access.log
async def rollup_day(session, day: date) -> int                          # 重算某天 + 评分卡
async def project_usage(principal, session, project_id, *, range="7d") -> UsageSummaryOut
async def project_cost_view(principal, session, project_id, *, range="7d") -> ProjectCostViewOut
async def scorecard(principal, session, project_id) -> ScorecardOut
async def export_usage_csv(principal, session, project_id, *, range="7d") -> str
async def overview(principal, session, *, range="7d") -> OverviewOut
async def team_usage(principal, session, *, range="7d") -> TeamUsageOut
async def ingest_now(principal, session) -> IngestResultOut              # 需要 team:manage
async def ingest_loop() -> None                                          # lifespan 周期任务
```

**关键规则**

1. **零侵入**：不要求应用埋点，数据只来自 Traefik access.log；router 名去掉 `@file`
   后缀后映射到 `m08_deployments.container_name`，从而归属到项目和团队。
2. **隐私**：`ip_hash = sha256(团队盐 + client_ip)[:32]`；`session_id =
   sha256(团队盐 + ip + ua)[:16]`；不存明文 IP、完整 UA、请求体与 query 参数值；
   UA 只保留 family（chrome/firefox/safari/edge/wechat/curl/bot/other）。
3. **口径**：PV 按请求数；UV 为区间内 `distinct ip_hash`（跨天不去重）；P95 用
   `percentile_cont`；`errors_5xx` 只统计 5xx；评分 `score_for` 由 UV(40) + 会话深度(30)
   + 错误率(20) + 回访(10) 构成，`grade` A≥80/B≥60/C≥40/D≥20/E。
4. **原始输出即事实**：解析失败的日志行计入 `skipped`，不猜测、不补全。
5. **只建议不执行**：M11 不触发任何删除、下线、停止部署的动作。
6. **成本交叉视图**（Day 21）：`project_cost_view` 把 M11 的 PV/UV 与 M04 的
   `project_cost` 合并，给出 `ai_cost_usd` 与 `cost_per_uv_usd`（uv=0 时为 null）；
   成本口径是调用时的价格快照，不是实时报价。M11 → M04 单向调用，M04 不感知 M11。
7. **补算**（Day 27）：`rollup_daily`/`score_apps` 按天 upsert；`POST /analytics/backfill`
   （team:manage）可重跑 1–90 天，启动时自动补最近 `ANALYTICS_STARTUP_BACKFILL_DAYS` 天。
8. **保留清理**（Day 28）：`POST /analytics/retention {days}`（owner/admin）删除
   `m11_visit_events` 中 `ts < now - days` 的数据，默认 30 天；只清原始事件，不动 rollup；
   分区未启用，靠 `(team_id,ts)`/`(project_id,ts)`/`(ts)` 索引 + 显式清理控制体积。

**验收（Day 17 实测）**：`check-day17.ps1` 真实部署一个 Python 服务，经 Traefik
访问 5 次（含 1 个 500），增量采集后 `pv=6, uv=1, errors_5xx=1, p95=2ms`；
运行总览 `running`、采样 `cpu=0.02%, mem=13.11MB`、重启后仍可访问；
非法 range 422、成员采集 403、跨团队 404。

---

## M12 生产流水线编排

**职责**：把「一句话需求」变成「一个可访问的应用」，并把每一步的状态、输入输出、
Token 与失败原因留成可审计的记录。M12 不做代码生成、不跑测试、不构建镜像，
这些能力分别属于 M03/M07/M08——**M12 只编排，不替代**。

**拥有的表**

| 表 | 关键列 | 说明 |
|---|---|---|
| `m12_production_runs` | `id, team_id, project_id, requirement_id, requirement_text, status, stage, prd, tasks, agent_ids, dev_run_id, test_run_id, build_id, deployment_id, app_url, max_fix_rounds, total_tokens, error_code, error_message, created_by, started_at, finished_at` | 一次生产；八段固定顺序 |
| `m12_production_steps` | `id, run_id, stage, seq, status, input, output, tokens, error_code, error_message, started_at, finished_at` | 每段的审计记录，`unique(run_id, stage)` |

**状态**

- Run：`pending → running → succeeded | failed | cancelled`。
- Step：`pending → running → succeeded | failed | skipped`。
- 8 段固定为 `requirement / prd / tasks / develop / test / build / deploy / verify`；
  同项目同时只允许一条 `pending/running`（`PRODUCTION_RUN_ACTIVE` 409）。

**对外 service 接口**

```python
async def create_run(session, principal, *, project_id, payload) -> ProductionRunOut
async def list_runs(session, principal, *, project_id) -> ProductionRunListOut
async def get_run(session, principal, *, run_id) -> ProductionRunOut
async def cancel_run(session, principal, *, run_id) -> ProductionRunOut
async def retry_run(session, principal, *, run_id) -> ProductionRunOut
def schedule(run_id) -> None                     # 后台 asyncio task
```

**规则**

1. **每段重建 Principal**：后台长任务不持有请求对象，每段用 `team_service.build_principal`
   重新加载，权限被撤销后下一段即失败。
2. **取消在段边界生效**：`cancel` 置 `cancelled`，正在跑的段结束后不再进入下一段；
   下游已启动的构建/部署不强行中断（避免半成品），由其自身状态收敛。
3. **重试 = 新 Run**：复用 requirement_id、需求文本与 agent_ids，不重复追加需求版本；
   PRD 重新生成。只允许 `failed/cancelled` 重试。
4. **PRD 由 Planner 生成**，入库 `runs.prd`，同时作为开发阶段的需求补充。
5. **验证口径**：从 backend 经 `http://traefik/` 带 `Host` 头请求 `app_url`，
   要求 40 秒内出现 `< 500` 且有响应体；这是「可访问」的最低标准。
6. **不越权**：M12 只调下游 service；不直接改 M03/M07/M08 的表。
7. **构建兜底**：进入构建前若工作区缺 `requirements.txt`，补一行注释再构建，
   避免模板 Dockerfile `COPY requirements.txt` 失败。

**验收（Day 19 实测）**：`check-day19.ps1` 建团队/项目/四角色 Agent，提交一条需求，
后台一次跑完 8 段（无人工写代码），`app_url` 返回 200 且含约定文案；
容器 `--memory/--cpus/--pids-limit` 断言通过；取消、重试、跨团队 404 负例通过。

---

## 附：跨模块禁令清单（代码审查用）

| 禁止 | 后果 |
|---|---|
| 从 `m0X.repo` 或 `m0X.models` 跨模块 import | CI 失败 |
| 在 api 层写业务 if / 直接查库 | 审查打回 |
| 直接在 PG 里 UPDATE `m03_tasks.status` | 状态机失序，审计断链 |
| 在 M08 里 import docker SDK | 安全红线 |
| 模块间共享表（A 模块读 B 模块的表） | 隐式耦合，禁止 |
| 日志打印 API Key 明文 / 用户密码 | 安全事件 |
| 在 M11 里存明文 IP / 请求体 / query 值 | 隐私红线（ADR-016） |
| 让 M11 的结果自动触发下线、删除、停容器 | 评分只是建议，决策必须有人 |
| 前端把 `errors.<CODE>` 之外的中文写进代码 | i18n 检查失败（ADR-015） |
| 建 `name_en` / `name_vi` 这类每语言一列 | 加语言要改表；必须用 `*_i18n jsonb`（ADR-015） |
| 在 M01 之外实现语言回退链 | 三套 fallback 必然不一致，必须调 `translate()` |
| 代码里写死语言清单（`["zh-CN","en","vi"]`） | 语言是数据，查 `m01_locales` |
