# API_CONVENTIONS — 接口规范（冻结）

> 所有 HTTP 接口必须遵守本文。这里没有写到的风格，默认按本文推断，不要自创。
> 前端 DTO 类型、OpenAPI 文档、错误码表都以本文为准。

---

## 1. 基础约定

| 项 | 规定 |
|---|---|
| Base URL | `http://<host>/api/v1`（前端经 Next rewrite 代理，避免 CORS） |
| 版本 | 路径版本 `/v1`；只做加法（加字段/加接口），不改语义、不删字段 |
| 编码 | UTF-8，`Content-Type: application/json` |
| 字段命名 | **snake_case**（ADR-12） |
| 时间 | ISO 8601 UTC 带 `Z`：`2026-12-02T15:56:50Z`；入参同时接受带时区偏移 |
| ID | UUID 字符串（`8-4-4-4-12`），不是数字 |
| 布尔 | `true/false`，不用 `0/1` |
| 空值 | 用 `null` 表示，**不省略字段**（缺字段和后端 bug 无法区分） |
| 枚举 | 小写下划线字符串：`in_progress`、`needs_human` |

### 1.1 资源命名

- 路径用**复数、kebab-case**：`/agent-runs`、`/test-runs`、`/market-apps`
- 子资源嵌套最多两层：`/projects/{project_id}/tasks` ✅，`/projects/{p}/tasks/{t}/runs/{r}/steps` ❌
  （超过两层改用顶层资源 + 过滤参数：`/agent-run-steps?run_id=...`）
- 动作型接口用 `POST /<resource>/{id}/<verb>`：`/deployments/{id}/restart`、`/tasks/{id}/pause`

---

## 2. HTTP 方法与状态码

| 场景 | 方法 | 成功码 | 说明 |
|---|---|---|---|
| 列表 | GET | 200 | 见 §4 分页 |
| 详情 | GET | 200 | |
| 创建 | POST | **201** + `Location` 头 | |
| 全量更新 | PUT | 200 | 幂等 |
| 局部更新 | PATCH | 200 | 只传要改的字段 |
| 删除 | DELETE | **204** 无 body | 软删除也返回 204 |
| 长任务触发 | POST | **202** + Job 资源 | 见 §6 |
| 幂等重放 | POST | 200 + 原结果 | 见 §5 |

错误码只用：`400 401 403 404 409 422 429 500 502 503`。

- `401`：未认证 / token 过期 → 前端触发刷新
- `403`：已认证但无权限
- `404`：资源不存在**或不属于当前团队**（不泄露存在性）
- `409`：状态冲突（如对 `succeeded` 的任务再 pause）
- `422`：请求体校验失败（FastAPI 默认行为）
- `429`：限流，带 `Retry-After`
- `503`：依赖不可用（DB/Redis/上游模型）

---

## 3. 统一响应包

### 3.1 单资源：**不包** `data`

```json
GET /api/v1/projects/9f1c...
200
{
  "id": "9f1c...",
  "team_id": "3a2b...",
  "name": "客户管理系统",
  "status": "active",
  "created_at": "2026-12-02T15:56:50Z"
}
```

> 理由：少一层解包，前端 `res.name` 而不是 `res.data.data.name`。

### 3.2 列表：`items` + `next_cursor`

```json
{
  "items": [ { "...": "..." } ],
  "next_cursor": "eyJpZCI6IjlmMWMiLCJ0cyI6IjIwMjYtMTItMDIifQ",
  "has_more": true
}
```

### 3.3 错误：`error` 对象

```json
{
  "error": {
    "code": "PROJECT_NOT_FOUND",
    "message": "项目不存在或不属于当前团队",
    "details": { "project_id": "9f1c..." },
    "request_id": "req_01HX..."
  }
}
```

规则：
- `code` 机器可读、**大写蛇形、全局唯一**、`<域>_<原因>`，见 §8 错误码表。
- `message` 给用户看的中文；不含堆栈、不含 SQL、不含密钥。
- `details` 可选，结构化上下文。
- `request_id` 必带，与日志、`X-Request-Id` 一致。

---

## 4. 分页 / 过滤 / 排序

- **默认游标分页**（大数据量、会持续插入的：日志、步骤、事件）
  `GET /agent-run-steps?run_id=...&limit=50&cursor=<opaque>`
- **小资源用 offset 分页**（项目、Skill、模板，量级 < 1k）
  `GET /projects?page=1&page_size=20` → 返回 `{items, total, page, page_size}`
- `limit`/`page_size` 上限 **100**，超限返回 422。
- 过滤：直接同名 query 参数 `?status=running&team_id=...`；多值用逗号 `?status=running,queued`。
- 排序：`?sort=-created_at,name`（`-` 表示降序），默认 `-created_at`。
  **只允许白名单字段排序**，其他值 422（防 SQL 注入）。

---

## 5. 幂等与并发

- 所有 `POST` 支持可选 `Idempotency-Key` 头（UUID）。同 key + 同路径 24h 内返回首次结果。
  **强制要求**：`POST /releases`、`POST /deployments`、`POST /images`（花钱/占资源的操作）。
- 并发修改用乐观锁：响应带 `etag`（= `updated_at` 的 base64），`PATCH/PUT` 可带 `If-Match`，
  不匹配返回 `409 RESOURCE_VERSION_CONFLICT`。
- 状态机冲突统一 `409 TASK_INVALID_TRANSITION`。

---

## 6. 长任务：202 + Job

同步接口不超过 **5 秒**。超过的一律异步：

```json
POST /api/v1/projects/{id}/builds
202 Accepted
Location: /api/v1/jobs/job_01HX...
{
  "job_id": "job_01HX...",
  "status": "queued",
  "resource": { "type": "image", "id": "img_..." },
  "poll_url": "/api/v1/jobs/job_01HX..."
}
```

进度获取两种：

1. 轮询 `GET /api/v1/jobs/{job_id}` → `{status, progress(0-100), message, result, error}`
2. 订阅 `GET /api/v1/jobs/{job_id}/events`（SSE，见 §7）

`job.status` ∈ `queued|running|succeeded|failed|cancelled`。

---

## 7. 实时推送（SSE）

- 端点：`GET /api/v1/tasks/{id}/events`、`GET /api/v1/deployments/{id}/logs`
- `Content-Type: text/event-stream`
- 每事件带 `event:` 与 `id:`（用于断线续传 `Last-Event-ID`）：

```
id: 1024
event: step
data: {"run_id":"...","seq":12,"kind":"tool","summary":"write_file src/app.py"}

event: status
data: {"task_id":"...","from":"running","to":"succeeded"}
```

- 事件类型固定集合：`status` `step` `log` `artifact` `error` `ping`（每 15s 一次保活）
- **不用 WebSocket**（V1.0 单向推送足够，SSE 更简单、可过代理）。

---

## 8. 错误码表（V1.0 全量）

| 域 | code | HTTP | 含义 |
|---|---|---|---|
| 通用 | `VALIDATION_FAILED` | 422 | 入参不合法 |
| 通用 | `UNAUTHENTICATED` | 401 | 未登录/令牌无效 |
| 通用 | `FORBIDDEN` | 403 | 无权限 |
| 通用 | `NOT_FOUND` | 404 | 资源不存在 |
| 通用 | `RATE_LIMITED` | 429 | 限流；登录失败超限时带 `Retry-After` 头与 `details.retry_after_seconds` |
| 通用 | `INTERNAL_ERROR` | 500 | 未预期异常 |
| 通用 | `DEPENDENCY_UNAVAILABLE` | 503 | DB/Redis/上游不可用 |
| 通用 | `RESOURCE_VERSION_CONFLICT` | 409 | 乐观锁冲突 |
| 通用 | `CONFLICT` | 409 | 通用冲突；业务码应优先用更具体的子类（如 `PROJECT_SLUG_TAKEN`），此码仅作兜底 |
| 通用 | `LOCALE_UNSUPPORTED` | 422 | 语言代码不在 `m01_locales` 中或未启用（ADR-015） |
| M01 | `AUTH_INVALID_CREDENTIALS` | 401 | 邮箱或密码错 |
| M01 | `AUTH_TOKEN_EXPIRED` | 401 | access token 过期 |
| M01 | `AUTH_REFRESH_REVOKED` | 401 | refresh 已失效（含复用检测触发，见 ADR-017） |
| M01 | `AUTH_EMAIL_TAKEN` | 409 | 邮箱已注册 |
| M01 | `TEAM_MEMBER_EXISTS` | 409 | 成员已存在 |
| M01 | `TEAM_ROLE_INSUFFICIENT` | 403 | 角色不足 |
| M01 | `TEAM_REQUIRED` | 409 | 当前用户不属于任何团队（先建团队再用项目等团队级资源） |
| M02 | `PROJECT_NOT_FOUND` | 404 | |
| M02 | `PROJECT_SLUG_TAKEN` | 409 | 团队内 slug 重复 |
| M02 | `PROJECT_ARCHIVED` | 409 | 已归档，不可写 |
| M03 | `AGENT_NOT_FOUND` | 404 | Agent 不存在，或不属于当前团队 |
| M03 | `AGENT_NAME_EXISTS` | 409 | 同团队内 Agent 名称重复 |
| M03 | `AGENT_DISABLED` | 409 | Agent 已停用，不能执行 |
| M03 | `AGENT_PROVIDER_MISSING` | 409 | Agent 引用的供应商已被删除，需重新指定 |
| M03 | `AGENT_OUTPUT_INVALID` | 422 | 模型输出不满足 `output_schema`，或被 `max_tokens` 截断（`details.hint`） |
| M03 | `AGENT_TOOL_UNKNOWN` | 422 | Agent 版本绑定了平台未注册的工具（`details.missing_tools`） |
| M03 | `AGENT_PROJECT_REQUIRED` | 422 | 带工具的 Agent 执行时没有 `project_id`；工具只作用于项目工作区 |
| M03 | `AGENT_STEPS_EXCEEDED` | 422 | 工具调用轮数超过 `max_steps`（`details.max_steps` 与 `details.tool_calls`） |
| M03 | `GRAPH_NOT_FOUND` | 404 | 任务图不存在，或不属于当前团队 |
| M03 | `GRAPH_INVALID_STATE` | 409 | 状态机不允许该操作（如对终态暂停、对已成功节点重试） |
| M03 | `GRAPH_ROLE_MISSING` | 409 | 团队缺少某个角色的启用 Agent（`details.missing`） |
| M03 | `GRAPH_INTERRUPTED` | 409 | 任务图因后端重启被标记中断，需重新发起 |
| M03 | `DEV_RUN_NOT_FOUND` | 404 | 开发流水线运行不存在，或不属于当前团队 |
| M03 | `DEV_AGENT_MISSING` | 422 | 缺少某个角色的启用 Agent，或 Coder 未绑定写文件工具（`details.missing_roles` / `missing_tools`） |
| M03 | `DEV_RUN_ACTIVE` | 409 | 同一项目已有 pending/running 的开发运行（`details.project_id`） |
| M03 | `DEV_RUN_NOT_CANCELLABLE` | 409 | 运行已结束或已取消，不能再取消（`details.status`） |
| M04 | `MODEL_PROVIDER_NOT_FOUND` | 404 | 供应商不存在，或不属于当前团队 |
| M04 | `MODEL_PROVIDER_NAME_EXISTS` | 409 | 同团队内供应商名称重复 |
| M04 | `MODEL_PROVIDER_DISABLED` | 409 | 供应商已停用，不能调用 |
| M04 | `MODEL_PROVIDER_ERROR` | 502 | 上游返回错误（`details.upstream_status` / `upstream_code`） |
| M05 | `SKILL_MANIFEST_INVALID` | 422 | SKILL.md 解析失败（缺 front-matter、key/semver 非法、字段超限） |
| M05 | `SKILL_VERSION_CONFLICT` | 409 | 版本冲突：内容被改（应新建版本）/ semver 复用 / 同一内容重复发布，`details.reason` 区分 |
| M05 | `SKILL_NOT_FOUND` | 404 | Skill 或指定版本不存在，或不属于当前团队 |
| M05 | `SKILL_PROMPT_TOO_LARGE` | 422 | 绑定的 Skill 正文合计超过注入预算（16000 字符），`details` 给出 `prompt_chars/limit` |
| M05 | `SKILL_UNAVAILABLE` | 409 | 运行前解析失败：绑定的 Skill 已被移除（fail-closed；停用不是错误，会被跳过并标注） |
| M07 | `TEST_RUN_NOT_FOUND` | 404 | 测试运行不存在，或不属于当前团队 |
| M06 | `WORKSPACE_PATH_ESCAPE` | 400 | 路径越界（`..`、绝对路径、符号链接逃逸） |
| M06 | `WORKSPACE_COMMAND_DENIED` | 403 | 命令不在沙箱白名单，或被拒绝的 git 子命令/选项 |
| M06 | `WORKSPACE_FILE_TOO_LARGE` | 413 | 超过读写上限（读 1MB / 写 2MB） |
| M06 | `WORKSPACE_FILE_NOT_FOUND` | 404 | 工作区或文件不存在 |
| M06 | `WORKSPACE_BINARY_FILE` | 415 | 二进制文件不能按文本读取 |
| M06 | `SANDBOX_UNAVAILABLE` | 503 | 沙箱不可达（**不降级为本地执行**） |
| M07 | `TEST_RUN_FAILED` | 500 | 测试执行异常 |
| M07 | `FIX_ATTEMPTS_EXHAUSTED` | 409 | 修复次数用尽 |
| M08 | `BUILD_NOT_FOUND` | 404 | 构建记录不存在，或不属于当前团队 |
| M08 | `BUILD_ACTIVE` | 409 | 同一项目已有 pending/building 的构建 |
| M08 | `BUILDER_UNAVAILABLE` | 503 | builder 服务不可达（没起来/网络不通） |
| M08 | `BUILD_FAILED` | — | 执行级：`docker build` 非 0 退出，原因写 `m08_images.error_code` |
| M08 | `BUILD_CRASHED` | — | 执行级：构建协程异常中断，写 `m08_images.error_code` |
| M08 | `DEPLOY_TARGET_NOT_FOUND` | 404 | 项目还没有部署目标，先 PUT `/deploy-target` |
| M08 | `DEPLOY_TARGET_CONFLICT` | 409 | 域名已被其他项目占用（`details.app_host`） |
| M08 | `DEPLOYMENT_NOT_FOUND` | 404 | 部署记录不存在，或不属于当前团队 |
| M08 | `DEPLOY_IMAGE_MISSING` | 422 | 镜像不是本项目成功构建的 tag（`details.image_ref`） |
| M08 | `DEPLOY_ACTIVE` | 409 | 同一项目已有 pending/deploying 的部署 |
| M08 | `DEPLOY_UNAVAILABLE` | 503 | builder 或容器运行时不可达 |
| M08 | `DEPLOY_CONTAINER_FAILED` | — | 执行级：`docker run` 非 0 退出，日志写 `m08_deployments.log` |
| M08 | `DEPLOY_CRASHED` | — | 执行级：部署协程异常中断，写 `m08_deployments.error_code` |
| M09 | `DEPLOYMENT_NOT_RUNNING` | 409 | 未运行，无法取日志/指标 |
| M09 | `CONTAINER_NOT_FOUND` | 404 | 部署记录还在，但 builder 找不到对应容器 |
| M10 | `TEMPLATE_NOT_FOUND` | 404 | |
| M10 | `MARKET_APP_NOT_FOUND` | 404 | 应用不存在、已下架，或私有条目对当前用户不可见 |
| M11 | `ANALYTICS_RANGE_INVALID` | 422 | `range` 不是 `24h/7d/30d`（或超出保留期） |
| M11 | `ANALYTICS_EXPORT_TOO_LARGE` | 413 | 导出超过 5 万行，需缩小 `range` |
| M12 | `PRODUCTION_RUN_NOT_FOUND` | 404 | 生产记录不存在，或不属于当前团队 |
| M12 | `PRODUCTION_RUN_ACTIVE` | 409 | 同一项目已有 pending/running 的生产流水线 |
| M12 | `PRODUCTION_RUN_NOT_CANCELLABLE` | 409 | 当前状态不能取消/重试 |
| M12 | `PRODUCTION_STAGE_FAILED` | 422 | 某一段失败；`code` 细化到阶段，`details` 带下游 run id |
| M12 | `PRODUCTION_TIMEOUT` | 504 | 某一段超过配置超时 |

> 新增错误码必须在此表登记，并保持 `<域>_<原因>` 格式。

---

## 9. 鉴权与权限

```
Authorization: Bearer <access_token>
```

- access 15 分钟，refresh 7 天（轮换，旧 refresh 立即失效）。
- 刷新：`POST /api/v1/auth/refresh`，body `{refresh_token}` → 新 `{access_token, refresh_token}`。
- 每个请求解析出 `Principal{user_id, team_ids, roles}`，注入到 service。
- **团队隔离由仓储层统一注入 `team_id` 条件**，不在各路由里手写。
- 权限判定：`can(principal, "project:write", team_id)`；无权限 = 403，跨团队 = 404。

### 9.0 已落地的认证接口（Day 3，ADR-017）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/auth/register` | 201，返回 `{user, tokens}`；邮箱重复 409 `AUTH_EMAIL_TAKEN` |
| POST | `/api/v1/auth/login` | 200，返回 `{user, tokens}`；失败 401 `AUTH_INVALID_CREDENTIALS` |
| POST | `/api/v1/auth/refresh` | 200，轮换后的 `{access_token, refresh_token}` |
| POST | `/api/v1/auth/logout` | 204，撤销该 refresh 所属整条 family（幂等） |
| GET | `/api/v1/auth/me` | 当前用户 + 我加入的团队 + `current_team_id`（顶部团队切换器数据源） |
| GET/POST | `/api/v1/teams` | 我的团队列表 / 创建团队（创建者成为 owner） |
| GET/PATCH | `/api/v1/teams/{id}` | 团队详情 / 改名与默认语言（`team:manage`） |
| GET/POST | `/api/v1/teams/{id}/members` | 成员列表 / 添加成员（`team:manage`） |
| PATCH/DELETE | `/api/v1/teams/{id}/members/{user_id}` | 改角色 / 移除成员（`team:manage`） |

- refresh token 是**一次性**的：每次刷新都签发新的，旧的立即置 `revoked_at`；
  已撤销的 token 再次出现视为泄露，**整条 family 一起撤销**并返回 401 `AUTH_REFRESH_REVOKED`。
- `X-Team-Id` 指向非本人团队 → 404（不作为 403，避免探测团队是否存在）；格式非法 → 422。
- 登录失败 10 次（同一邮箱或同一 IP，15 分钟窗口）→ 429 `RATE_LIMITED` + `Retry-After`；
  计数在 Redis，Redis 不可用时 **fail-open**（宁可放过也不把所有人锁在门外）。

### 9.0.1 已落地的项目接口（Day 4，ADR-018）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/projects` | 团队内项目列表；`?status=draft\|active\|archived`、`?q=` 按名称/slug 模糊；按 `updated_at` 倒序 |
| POST | `/api/v1/projects` | 201；可带 `requirement`（等价于「创建 + 追加第 1 版」），带需求时直接 `active` |
| GET | `/api/v1/projects/{id}` | 详情（含 `tech_stack`、`locales`、`status`） |
| PATCH | `/api/v1/projects/{id}` | 改名/描述/技术栈/Git 地址/状态；`git_url: ""` 表示清空 |
| DELETE | `/api/v1/projects/{id}` | 204，**软删除**（`team:manage`） |
| GET | `/api/v1/projects/{id}/requirements` | 需求版本栈，版本倒序 |
| GET | `/api/v1/projects/{id}/requirements/latest` | 最新一版（Agent 上下文入口） |
| POST | `/api/v1/projects/{id}/requirements` | 201，追加需求（`project:write`） |
| GET | `/api/v1/projects/{id}/configs` | 项目配置 `{project_id, values}` |
| PATCH | `/api/v1/projects/{id}/configs` | `{"values": {...}}` 覆盖；**值为 `null` 表示删除该键** |
| GET | `/api/v1/projects/{id}/members` | 项目成员列表（`team:manage`）；`{items}` |
| POST | `/api/v1/projects/{id}/members` | 201，`{email, role}`，role=`editor\|viewer`；目标必须已在团队 |
| PATCH | `/api/v1/projects/{id}/members/{user_id}` | 改项目角色（`team:manage`） |
| DELETE | `/api/v1/projects/{id}/members/{user_id}` | 204（`team:manage`） |
| GET | `/api/v1/projects/{id}/scorecard` | 评分卡（`analytics:read` summary；viewer 可读，仅 score/grade/day） |
| GET | `/api/v1/projects/{id}/usage/export` | CSV（`analytics:export`；仅 owner/admin，不含 ip_hash/session_id） |
| GET | `/api/v1/projects/{id}/cost-view?range=24h` | 项目成本 vs 使用量：`ai_cost_usd`、`cost_per_uv_usd`（uv=0 为 null）、`by_model`、PV/UV/请求/错误（`analytics:read` detail） |
| GET | `/metrics` | **根路径，不在 `/api/v1`**：Prometheus 文本（容器实时资源 + 近 24h 按模型请求/token/成本）；`METRICS_ENABLED=false` 时 404，无鉴权，公网需前置限制 |

- 团队来自 `X-Team-Id`（或 `Principal.active_team_id`），路由**不接受 `team_id` 参数**；
  另一团队的项目一律 404 `PROJECT_NOT_FOUND`，不是 403。
- 无团队时访问项目接口 → 409 `TEAM_REQUIRED`。
- 状态机：`draft→active|archived`、`active→archived`、`archived→active`；非法流转与未知 `tech_stack` 键 → 422 `VALIDATION_FAILED`。
- 归档项目只读：改名称/需求/配置 → 409 `PROJECT_ARCHIVED`。
- 需求版本 `version = 当前条数 + 1`，只追加不覆盖；`raw_text` 保留用户原话（1–20000 字）。
- **项目成员白名单（Day 20，ADR-036）**：项目有成员行后，非 owner/admin 只能访问名单内项目，
  名单外 404；无成员行时按团队矩阵。项目角色只收窄：`viewer` 只读、`editor` 可写，
  部署仍要求团队 `deploy:execute`。

### 9.0.2 已落地的工作区接口（Day 5，ADR-019）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/projects/{id}/workspace` | 201，初始化（幂等）：建目录、`git init -b main`、写 `.gitignore`、首个提交 |
| GET | `/api/v1/projects/{id}/workspace` | `{project_id, path, initialized, branch, head}` |
| GET | `/api/v1/projects/{id}/workspace/tree?path=` | 递归文件树（`path` 相对工作区根；忽略 `.git/node_modules/__pycache__/.venv/.next/dist`） |
| GET | `/api/v1/projects/{id}/workspace/file?path=` | 文本内容（≤1MB；含 NUL 字节 → 415） |
| PUT | `/api/v1/projects/{id}/workspace/file` | `{path, content, commit_message?}`；可选提交 |
| DELETE | `/api/v1/projects/{id}/workspace/file?path=` | 204；非空目录 → 422 |
| GET | `/api/v1/projects/{id}/workspace/git/status` | `{branch, dirty, entries:[{status, path}]}` |
| GET | `/api/v1/projects/{id}/workspace/git/diff?path=` | 未提交变更的 unified diff `{path, diff, truncated}`；`path` 为空 = 整个工作区；未跟踪文件合成 `new file` diff；≤200,000 字符 |
| GET | `/api/v1/projects/{id}/workspace/git/log?limit=` | 提交历史（`sha, subject, author, committed_at`），1–100 |
| POST | `/api/v1/projects/{id}/workspace/git/commit` | `{message}`；无变更 → 422；返回 `{sha, message, files_changed}` |
| POST | `/api/v1/projects/{id}/workspace/exec` | 在沙箱内执行白名单命令：`{argv[1..64], timeout_seconds 1..120, env}` |

- 工作区路径由 `team.slug + project.slug` **推导**，不落库；项目改名不移动目录。
- 所有 `path` 都是相对工作区根的路径；`..`、绝对路径、穿过符号链接 → 400 `WORKSPACE_PATH_ESCAPE`。
- `exec` **没有 shell**：`argv` 直接传给 `subprocess.run(shell=False)`；白名单外的可执行文件 → 403；
  `git` 额外禁 `push/fetch/pull/clone/remote/submodule/archive/...` 与 `-c/--config-env/--exec-path`、工作树外目录。
- 写操作与 `exec` 需要 `project:write`；读需要 `project:read`；归档项目一律 409 `PROJECT_ARCHIVED`。
- 沙箱不可达 → 503 `SANDBOX_UNAVAILABLE`，**不做本地降级执行**（否则隔离形同虚设）。

### 9.0.3 已落地的模型供应商接口（Day 6，ADR-021）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/providers` | 团队内供应商列表；**只回 `api_key_last4`，永不明文** |
| POST | `/api/v1/providers` | 201；`{name, kind, base_url, api_key, models[], enabled, resolve_ips?}`，Key 加密入库 |
| GET | `/api/v1/providers/{id}` | 详情（权限 `project:read`） |
| PATCH | `/api/v1/providers/{id}` | 改名/换 Base URL/换 Key/改模型清单/启停（`model:admin`） |
| DELETE | `/api/v1/providers/{id}` | 204（`model:admin`）；用量记录保留 |
| POST | `/api/v1/providers/{id}/test` | **200 + `{ok, message}`** 表达失败，不抛 502；可传 `model` 与 `prompt` |
| POST | `/api/v1/providers/{id}/chat` | 最小可用调用：`{model, messages[], temperature, max_tokens, project_id}` |
| GET | `/api/v1/providers/usage?since_hours=24&project_id=` | 计量汇总：请求数、成功/失败、token 合计、`cost_usd`、`by_model`（含成本）、`by_agent` |
| GET | `/api/v1/providers/usage/events?since_hours=24&limit=20&offset=0` | 调用事件分页：provider/model/project/agent/tokens/latency/status/error/cost；`{items,total,has_more}` |

- 写操作需要 `model:admin`；读需要 `project:read`；跨团队读 → 404 `MODEL_PROVIDER_NOT_FOUND`。
- `chat` 失败**也写入用量记录**（`status=error`，token 记 0），否则「连续失败的供应商」在报表里看起来没被使用。
- 上游不返回 `usage` 时按 `len/4` 估算并标记，计量口径以上游返回为准
  （实测网关会把 18 字提示计成 3468 token，它注入了自己的系统提示）。
- **路由顺序**：`GET /providers/usage` 必须注册在 `GET /providers/{provider_id}` 之前，否则 `usage` 会被当成 UUID 解析。
- 密钥密文格式 `v1.<nonce>.<ct>`（AES-256-GCM，根密钥由 `SECRET_KEY` 经 HKDF 派生）；
  `SECRET_KEY` 一旦更换，已存 Key 全部不可解，必须重填。
- 可选字段 `resolve_ips`（逗号分隔 IP）：**填了就跳过 DNS，只连这些地址**，SNI/证书仍按原域名。
  用于「网关 DNS 解析到不可达节点」的情况（实测 `api.a6api.vip` 换过一次 DNS，旧记录可用）。
  非法 IP → 422 `VALIDATION_FAILED`；PATCH 传空串表示清除、回到系统 DNS。

### 9.0.4 已落地的 Agent 接口（Day 7，ADR-022）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/agents/templates` | 四个内置角色模板（`planner/architect/coder/tester`），**只读常量，不预置数据** |
| GET | `/api/v1/agents/tools` | 平台内置工具清单（Day 11；`name/description/parameters`，参数是 JSON Schema） |
| GET | `/api/v1/agents` | 团队内 Agent 列表（含当前版本 `version`） |
| POST | `/api/v1/agents` | 201；`{name, role, provider_id, model, system_prompt, output_schema?, temperature, max_tokens, max_steps, skills[], tools[]}`，同时创建 version 1 |
| GET | `/api/v1/agents/{id}` | 详情 + 当前版本 |
| PATCH | `/api/v1/agents/{id}` | 元数据与启停；**行为字段（prompt/schema/temperature/max_tokens/max_steps/skills/tools）有变化才追加新版本** |
| DELETE | `/api/v1/agents/{id}` | 204；运行记录随 Agent 级联删除 |
| GET | `/api/v1/agents/{id}/versions` | 版本历史（不可变，只追加） |
| POST | `/api/v1/agents/{id}/run` | `{input, project_id?}` → `{status, text, data, prompt_tokens, completion_tokens, total_tokens, latency_ms, agent_version, skills[], tool_calls[]}` |
| GET | `/api/v1/agents/{id}/runs?limit=` | 最近运行记录（含失败） |

- 管理（建/改/删）需要 `model:admin`；执行需要 `project:write`；读需要 `project:read`；跨团队一律 404 `AGENT_NOT_FOUND`。
- **运行时锁版本**：执行开始时取快照，跑的过程中改 Agent 不影响本次执行；`agent_version` 记录在运行行上。
- 结构化输出：`output_schema` 非空时要求模型只输出 JSON，平台去除 ``` 围栏后解析；失败 → 422 `AGENT_OUTPUT_INVALID`。
- `finish_reason == "length"` **单独归因**（推理模型常见）：`details.hint` 提示调大该 Agent 的 `max_tokens`，
  而不是笼统地说「模型不会输出 JSON」。
- 每次执行（成功或失败）都写 `m03_agent_runs`，并计入 M04 用量（失败也记一行，`status=error`）。
- **工具循环（Day 11，ADR-027）**：`tools` 非空时按 OpenAI `tools` 协议调用模型；每轮把 `assistant.tool_calls`
  与 `role=tool` 结果回填，最多 `max_steps` 轮，超限 → 422 `AGENT_STEPS_EXCEEDED`。工具只在
  `project_id` 对应的工作区内执行（缺项目 → 422 `AGENT_PROJECT_REQUIRED`）。每次调用写
  `m03_agent_tool_calls`（step/tool/arguments/status/exit_code/duration_ms/output_preview），
  同一份快照也随 `run.tool_calls` 返回。

### 9.0.5 已落地的任务编排接口（Day 9，ADR-024）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/graphs?status=&limit=` | 团队内任务图列表（含节点、边、`total_tokens`） |
| POST | `/api/v1/graphs` | **202**；`{project_id?, name?, input, nodes[{node_key, agent_id, name?}], edges[{from_key, to_key}], max_attempts, max_parallelism, step_timeout_seconds}`；建图时做 Kahn 判环 |
| POST | `/api/v1/graphs/from-template` | **202**；`{input, max_attempts?, max_parallelism?, step_timeout_seconds?}`，按 `planner` → `architect` → `coder` → `tester` 生成线性 DAG |
| GET | `/api/v1/graphs/{id}` | 详情：状态、每节点状态/尝试次数/依赖/tokens/耗时/输出、最终输出 |
| GET | `/api/v1/graphs/{id}/events?limit=` | 状态事件流（只追加，Day 24 时间轴数据源） |
| POST | `/api/v1/graphs/{id}/pause` | **202**；`pending/running` → `paused`，在节点边界生效 |
| POST | `/api/v1/graphs/{id}/resume` | **202**；`paused` → `running` |
| POST | `/api/v1/graphs/{id}/cancel` | **202**；`pending/running/paused` → `cancelled`，正在跑的模型调用不打断 |
| POST | `/api/v1/graphs/{id}/nodes/{node_id}/retry` | **202**；只把失败节点放回队列，已成功节点不重跑 |
| DELETE | `/api/v1/graphs/{id}` | 204；仅终态可删 |

- 建与执行需要 `project:write`；读需要 `project:read`；跨团队一律 404 `GRAPH_NOT_FOUND`。
- **异步语义**：接口返回 202 与初始快照，执行在后台进行；前端每 4 秒轮询详情，直到 `succeeded/failed/cancelled`。
- **依赖语义**：节点「就绪」= 所有前驱都 `succeeded`；前驱失败则该节点永远不就绪，整图以 `GRAPH_BLOCKED` 失败并指明被阻塞的节点。
- 节点存的是 **Agent 快照**（`agent_name/role/agent_version/model`），事后改 Agent 不会让历史记录失真。
- 单节点超时归因 `STEP_TIMEOUT`（504），与模型报错分开；失败按 `max_attempts` 退避重试（2s/5s/10s）。
- 建图时成环 → 422 `VALIDATION_FAILED`，`details.nodes` 给出成环的节点键；边引用不存在的节点同样 422。
- 后端重启时 `running/paused/pending` 的图被标记 `failed`（`GRAPH_INTERRUPTED`），**V1.0 不自动续跑**（避免双倍计费）。
- Day 27 起同样处理开发运行/生产运行/部署：分别写 `DEV_RUN_INTERRUPTED`、`PRODUCTION_INTERRUPTED`、
  `DEPLOY_INTERRUPTED`；它们只出现在运行记录的 `error_code`，不是 HTTP 错误码；开发运行可 `retry`。
- 对终态调用 `pause`/`cancel`、对非失败节点 `retry` → 409 `GRAPH_INVALID_STATE`。

### 9.0.6 已落地的 Skill 接口（Day 10，ADR-025）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/skills?category=&enabled=&q=&limit=` | 团队内 Skill 列表（含当前版本），`q` 匹配 slug/name/description |
| POST | `/api/v1/skills` | **201**；`{content, enabled?}`，`content` 是完整 SKILL.md；同 key 同内容 → 409，key 冲突但内容不同也 409（请走新版本） |
| POST | `/api/v1/skills/validate` | 只解析不落库；返回 `manifest/body_chars/checksum`，失败 422 |
| GET | `/api/v1/skills/{id}` | 详情 + 当前版本元数据（不含正文） |
| PATCH | `/api/v1/skills/{id}` | `{enabled}`；技能内容不可改，改内容请发新版本 |
| GET | `/api/v1/skills/{id}/versions` | 版本历史（倒序） |
| POST | `/api/v1/skills/{id}/versions` | **201**；发布新版本；key 必须与 Skill 一致，semver/checksum 不可重复 |
| GET | `/api/v1/skills/{id}/versions/{version}` | 指定版本详情，**含完整 SKILL.md 原文** |
| POST | `/api/v1/skills/preview` | `{slugs[]}` → 渲染后的注入文本、`prompt_chars`、`missing`、`over_limit` |

- 读需要 `project:read`，导入/发布/启停需要 `skill:write`；跨团队一律 404 `SKILL_NOT_FOUND`。
- **版本不可变**：`m05_skill_versions` 只追加，整数 `version=max+1`；semver 与 checksum 在同一 Skill 内唯一。
- **内容寻址**：`checksum=sha256(原文)`，用于「内容没变就不要发新版本」的判定与审计。
- Agent 的 `skills[]` 存 slug；绑定校验在创建/更新时（422 带 `missing_skills`），运行时再解析一次
  （缺失 409 `SKILL_UNAVAILABLE`，停用跳过）。注入按 `Agent.system_prompt → Skill 段 → output_schema 要求`
  顺序拼接，总预算 16000 字符，超限 422 `SKILL_PROMPT_TOO_LARGE`。
- 每次运行把 Skill 快照写进 `m03_agent_runs.input.skills`，并通过 `RunOut.skills` 返回
  （`slug/name/version/semver/enabled/injected/checksum`），事后再改 Skill 不影响历史解释。

### 9.0.7 已落地的开发流水线接口（Day 12，ADR-028）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/dev-runs?project_id=&limit=` | 团队内开发运行列表（含步骤） |
| POST | `/api/v1/dev-runs` | **202**；`{project_id, requirement(10..20000), agent_ids?, max_fix_rounds?(0..3)}`，返回初始快照，后台开跑 |
| GET | `/api/v1/dev-runs/{id}` | 运行详情：`status/stage/round/test_exit_code/output/steps[]`，轮询用 |
| POST | `/api/v1/dev-runs/{id}/cancel` | 取消排队/运行中的任务，在阶段边界生效；只对 `pending/running` 有效 |
| POST | `/api/v1/dev-runs/{id}/retry` | **202**；仅 `failed/cancelled`；用原 requirement/agent 快照/增量标记新建一次运行，不覆盖历史（Day 27） |

- 发起与取消需要 `project:write`，读需要 `project:read`；跨团队一律 404 `DEV_RUN_NOT_FOUND`。
- **四角色**：`planner → architect → coder → tester`；不传 `agent_ids` 时按角色取团队里第一个启用的 Agent。
  缺角色 → 422 `DEV_AGENT_MISSING`，Coder 必须绑定 `read_file/write_file/list_dir`（否则无法改工作区）。
- **测试由平台跑**：`python -m unittest discover -v` 在沙箱内执行，真实退出码写 `test_exit_code`，
  不依赖 Tester Agent 的自我判断；Tester 只负责读测试输出与代码 diff 做归因。
- 测试失败 → 带失败输出让 Coder 修复，最多 `max_fix_rounds` 轮；每轮 `round` 递增，步骤表记录 `stage/round`。
- 同一项目同时只允许一个 `pending/running` 运行（409 `DEV_RUN_ACTIVE`）；执行串行，避免并发改同一工作区。
- 每一步写 `m03_dev_steps`（阶段、角色、Agent 版本快照、tokens、耗时、错误），最终摘要进 `output.summary`。
- 后端重启会把未完成的运行标成 `failed` 并写明原因（V1.0 不自动续跑，避免重复扣费与半成品文件）。

### 9.0.8 已落地的测试中心接口（Day 14，ADR-030）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/v1/projects/{project_id}/tests/run` | **202**；在工作区执行 `python -m unittest discover -v`，返回 `pending` 运行，后台最多并行 2 个 |
| GET | `/api/v1/projects/{project_id}/tests/runs?limit=` | 运行历史（倒序，含解析出的用例） |
| GET | `/api/v1/projects/{project_id}/tests/summary?limit=` | 通过率、用例通过数、最近状态与趋势点 |
| GET | `/api/v1/tests/runs/{run_id}` | 运行详情（含 `cases[]` 与原始 `output`） |

- 触发运行需要 `project:write`，其余读接口需要 `project:read`；跨团队读项目或运行一律 404。
- **状态由平台判定**：`total == 0` → `error`；退出码 0 且无失败/错误 → `passed`；有失败/错误 → `failed`；
  其余 → `error`。不接受模型对「测试是否通过」的判断。
- **输出即事实**：`output` 原样保存（≤ 200,000 字符），用例是解析视图；解析器改进后可重放历史输出。
- **失败归因** `kind` 为启发式：`syntax/import/timeout/environment/assertion/runtime/unknown`，
  只用于排序与提示，不参与通过判定；`file_path`/`line_no` 来自调用栈最后一帧。
- 超时 120 秒（与沙箱上限一致），超时按 `error` 记录；运行异常本身记 `TEST_RUN_CRASHED`（执行级码，
  只写入运行记录，不通过 HTTP 返回）。

### 9.0.9 已落地的构建中心接口（Day 15，ADR-031）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/projects/{project_id}/builds?limit=` | 构建历史（倒序，含 `build_log`） |
| POST | `/api/v1/projects/{project_id}/builds` | **202**；按当前工作区排队构建，返回 `pending` 记录；同项目已有 pending/building → 409 `BUILD_ACTIVE` |
| GET | `/api/v1/projects/{project_id}/builds/dockerfile` | Dockerfile 预览：`source=workspace`（仓库自带）或 `generated`（平台按技术栈生成） |
| GET | `/api/v1/builds/{build_id}` | 构建详情（状态、日志、镜像 ID、大小、耗时） |

- 触发构建需要 `project:write`，其余读接口需要 `project:read`；跨团队一律 404。
- **唯一持有 docker.sock 的是 builder 容器**：backend 不挂 socket，只通过 `BUILDER_URL` +
  `X-Builder-Token` 调用；builder 只接受 `/workspaces` 下的 context 与固定 tag 规则
  `aifactory/apps/<slug>:vN`，命令用固定 argv、不经 shell。
- **版本号按项目自增**（`v1, v2, …`），tag 全局唯一；`commit_sha` 记录构建时的提交，便于回溯。
- 生成规则：`package.json` → Node；`requirements.txt`/`pyproject.toml`/`*.py` → Python；
  `index.html` → 静态 Nginx；都无法识别 → 需要用户自带 Dockerfile。仓库自带 `Dockerfile`
  （或 `docker/Dockerfile`）永远优先。
- 失败也是记录：`status=failed` + `error_code=BUILD_FAILED` + 完整 `build_log`；builder 不可达
  返回 503 `BUILDER_UNAVAILABLE`，构建记录同时落库。

### 9.0.10 已落地的部署接口（Day 16，ADR-032）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/projects/{project_id}/deploy-target` | 读取部署目标（未配置返回 `null`） |
| PUT | `/api/v1/projects/{project_id}/deploy-target` | 创建或更新目标；首次从 `DEPLOY_PORT_START/END`（默认 14100–16100）分配宿主机端口，除非超管显式释放，之后固定；`host_port` 为宿主机端口（释放后为 null，重新配置或发布时再分配），`port` 为容器内端口 |
| GET | `/api/v1/projects/{project_id}/deployment-plan` | 部署页上下文：目标、可部署镜像、已占端口、`base_domain` |
| POST | `/api/v1/projects/{project_id}/deployments` | **202**；`body` 二选一：`{"image_ref": "..."}` 或 `{"build_id": "..."}`；同项目已有 pending/deploying → 409 `DEPLOY_ACTIVE` |
| GET | `/api/v1/projects/{project_id}/deployments?limit=` | 部署历史（倒序，含日志） |
| GET | `/api/v1/deployments/{deployment_id}` | 部署详情 |
| POST | `/api/v1/deployments/{deployment_id}/stop` | 停止容器（`deployed` → `stopped`） |
| POST | `/api/v1/deployments/{deployment_id}/start` | 重新启动（`stopped` → `deployed`） |

- 部署需要 `project:write`，读接口需要 `project:read`；跨团队一律 404。
- 一个项目一个目标（`m08_deploy_targets`）；每次上线追加一条 `m08_deployments`，`revision` 自增；
  容器名 `aif-app-<slug>-v<N>`，固定宿主机端口映射到应用容器端口，网络固定 `aif-edge`。
- backend 仍不碰 docker.sock：容器启停都发到 builder 的 `/containers/*`；builder 只接受
  `aif-app-*` 容器名与固定宿主机端口（默认 14100–16100）。
- 访问地址以部署结果的 `url` 为准。`DEPLOY_URL_MODE=port`（默认）返回 `http://<DEPLOY_PUBLIC_HOST>:<host_port>`；`https` 返回 `https://app-<无连字符的项目 UUID>.<DEPLOY_BASE_DOMAIN>`。HTTPS 模式下 PUT 目标时省略 `app_host` 或回传该项目的分配值，拒绝其他域名。旧目标不匹配时，发布和回滚前须重新 PUT（保留原有 `env` 等配置）。历史记录不改写。
- 路由：Traefik 3.1 的 Docker provider 只支持 Docker API 1.24（本机 Engine 29 最低 1.44），
  因此部署时由 builder 同时写 `traefik-dynamic` 卷里的 file provider 配置；停止时把文件
  改名为 `.yml.off`，启动时恢复。真实内网部署时把 `DEPLOY_BASE_DOMAIN` 换成内网域名即可。
- 重新部署会先停掉上一版仍在运行的容器（单实例）；历史记录保留，供 Day 18 回滚。

### 9.0.11 已落地的运行与使用分析接口（Day 17，ADR-033）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/projects/{project_id}/runtime` | 容器总览：状态、退出码、重启次数、最新 CPU/内存、异常列表 |
| POST | `/api/v1/projects/{project_id}/runtime/sample` | **202**；立即采样一次并返回最新总览 |
| GET | `/api/v1/projects/{project_id}/runtime/stats?deployment_id=&limit=` | 历史采样点 |
| GET | `/api/v1/deployments/{deployment_id}/logs?tail=` | 容器日志（1–500 行，读取即入库） |
| POST | `/api/v1/deployments/{deployment_id}/restart` | 重启容器并恢复路由 |
| GET | `/api/v1/projects/{project_id}/usage?range=24h\|7d\|30d` | 项目使用量：PV/UV/会话/5xx/P95/评分 + 日点 |
| GET | `/api/v1/analytics/apps?range=` | 团队内应用对比（按 PV 降序） |
| POST | `/api/v1/analytics/ingest` | 手动增量采集 access.log（需要 `team:manage`） |
| POST | `/api/v1/analytics/backfill` | **200**；`{days(1..90)}`，按天重跑 rollup 与评分（需要 `team:manage`），返回 `{days,rows,from_day,to_day}`（Day 27） |
| POST | `/api/v1/analytics/retention` | **200**；`{days(1..365)}` 默认 30，删除早于保留期的访问事件（需要 `team:manage`），返回 `{days,removed,cutoff}`（Day 28） |
| GET | `/metrics` | Prometheus 文本（`METRICS_ENABLED` 可关）；容器实时 CPU/内存、模型 24h 用量/成本、Traefik 日志字节/解析质量（Day 28） |

- 运行数据需要 `project:read`，重启需要 `project:write`；使用分析需要 `analytics:read`
  （owner/admin/member/viewer），手动采集需要 `team:manage`（owner/admin）；跨团队一律 404。
- 采样：后台每 30 秒对所有 `deployed` 容器执行，单次失败只记日志；异常判据为未 running、
  `restart_count > 0`、CPU ≥ 80%、内存 ≥ 512MB。
- 采集：`m11_ingest_cursors` 记录 inode+offset 增量读取；日志轮转或截断时从头重读；
  `skipped` 计入解析失败行。采集完成后汇总当天并清理超过 30 天的事件。
- 隐私：只存 `ip_hash`（盐 + IP）、UA family 与会话哈希，不存明文 IP/完整 UA/query 值。

### 9.0.12 已落地的模板中心接口（Day 22，ADR-038）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/templates` | 内置三模板 + 团队模板 |
| GET | `/api/v1/templates/{key}` | 模板详情（8 个文件正文） |
| POST | `/api/v1/templates/{key}/instantiate` | **201**；建项目并写入模板文件 |
| POST | `/api/v1/templates/{key}/initialize` | 200；把模板套用到已有空项目 |
| POST | `/api/v1/templates/{key}/copy` | **201**；复制为团队模板（默认 key `<key>-team`） |

- 读需要 `project:read`，实例化/初始化/复制需要 `project:write`；未知模板 404 `TEMPLATE_NOT_FOUND`。
- `initialize` 只接受除 `.gitignore` 外为空的工作区，重复套用 422 `VALIDATION_FAILED`。

### 9.0.13 已落地的应用市场接口（Day 23，ADR-039）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/market/apps?q=&include_inactive=` | 团队市场条目；`include_inactive` 仅 owner/admin 生效 |
| GET | `/api/v1/market/apps/{id}` | 条目详情，并自增 `view_count` |
| POST | `/api/v1/market/apps` | **201**；上架（同一项目 upsert） |
| PATCH | `/api/v1/market/apps/{id}` | 修改标题/简介/可见性 |
| POST | `/api/v1/market/apps/{id}/delist` | 下架 |
| POST | `/api/v1/market/apps/{id}/relist` | 重新上架 |
| POST | `/api/v1/market/apps/{id}/clone` | **201**；复制为新项目，`install_count+1` |

- 读需要 `project:read`，写/复制需要 `project:write`；私有条目对非发布者 404 `MARKET_APP_NOT_FOUND`。
- 卡片指标不在本接口返回：前端并行取 `/analytics/team?range=7d`，按 `project_id` 合并。

### 9.0.14 已落地的开发可视化、运营看板与项目 Skill 接口（Day 24/25，ADR-040）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/analytics/overview?range=24h|7d|30d` | 团队全部应用、汇总 PV/UV/成本、因子分解、资源、A/B/C/D 建议 |
| GET | `/api/v1/analytics/overview/export?range=` | CSV 导出；仅 `analytics:export`，不含 `ip_hash` / `session_id` |
| GET | `/api/v1/skills/projects/{project_id}/skills` | 项目 Skill 绑定列表（`project:read`） |
| POST | `/api/v1/skills/projects/{project_id}/skills` | **201**；绑定 Skill（`project:write`） |
| PATCH | `/api/v1/skills/projects/{project_id}/skills/{skill_id}` | 固定版本 / 启停 |
| DELETE | `/api/v1/skills/projects/{project_id}/skills/{skill_id}` | **204**；解绑 |

- `overview` 对 viewer 只返回其可见项目；`export` 对 viewer/member 返回 403 `FORBIDDEN`。
- 项目 Skill 跨团队一律 404 `PROJECT_NOT_FOUND`；开发运行的 `skill_snapshot` 是解析结果快照。
- `POST /api/v1/dev-runs` 新增可选 `requirement_id` 与 `incremental`；增量运行读取工作区文本上下文并记录 `base_commit`。

### 9.0.15 已落地的审计日志接口（Day 26，ADR-041）

- `GET /audit-logs`：团队审计（仅 `team:manage`，跨团队 404）。查询参数：`action`、`since_hours`（默认 168，1–8760）、`limit`（默认 100，1–500）、`offset`。
- 响应：`{items:[{id, team_id, user_id, user_email, action, method, path, status_code, ip, detail, created_at}], total}`。
- 写入：变更请求（POST/PUT/PATCH/DELETE）由中间件在响应后自动记录；`POST /auth/login` 成功/失败由登录路由显式记录（失败无 `team_id`）。审计写入失败只告警，不影响业务响应。
- `detail` 不记录请求体、密码、API Key；响应绝不返回明文密钥。

### 9.0.16 应用托管控制台

以下路径相对于 `/api/v1`，均须 Bearer 令牌。`GET /auth/me` 顶层 `is_superadmin` 是独立平台标志，按请求从数据库读取，不写入 JWT。团队 owner/admin 不自动拥有该标志。初始超管由服务器启动环境配置创建，已有账号仅允许服务器 CLI 授权或撤销。`GET /auth/me` 顶层 `timezone` 返回 `APP_TIMEZONE` 的 IANA 时区名（默认 `UTC`），供控制台显示时间，API 时间戳仍为 UTC。

| 方法 | 路径 | 范围 |
| --- | --- | --- |
| GET | `/console/apps?days=7` | 当前登录人发布的当前版本（运行中或已停止），仅限仍有 `deploy:execute` 权限的活跃团队。 |
| GET | `/console/platform?days=7` | 仅超管，其他用户 403。返回团队、账号、团队成员关系、项目成员关系、项目及当前部署/最近发布状态，不含源码、日志、环境变量或凭据。 |
| POST | `/console/platform/apps/{deployment_id}/{action}` | 仅超管，`action` 为 `start`（已停止）、`stop` 或 `restart`（运行中），成功 204。 |
| DELETE | `/console/platform/apps/{deployment_id}` | 仅超管。移除当前容器（可中断运行中的实例）及路由，标记 `container_removed_at`，清空当前部署指针。保留源码、镜像、历史和固定端口，成功 204。 |
| GET | `/console/platform/projects/{project_id}/cleanup` | 仅超管。返回当前部署 ID、最新部署序号、端口、可释放状态与各版本资源（UUID、类型、版本、tag、逻辑字节数、当前/保护标志）。 |
| POST | `/console/platform/projects/{project_id}/cleanup` | 仅超管。提交预览的 `current_id`、`latest_revision`、`host_port`，以及 `ids`（最多 50 个资源 UUID）、`release_port`（默认 false）。成功 200，部分完成 207；结果含 `removed`、`absent`、`skipped` UUID 列表和 `released_port`。 |
| POST | `/console/apps/{deployment_id}/start`、`/console/apps/{deployment_id}/stop` | 本人当前实例，成功 204。 |
| DELETE | `/console/apps/{deployment_id}` | 删除本人当前容器及路由、清空当前部署指针，保留历史和端口，成功 204。 |

控制台项目行的 `disk` 包含 `image_bytes` 和 `writable_bytes`，按项目统计 Docker 镜像逻辑大小和容器可写层，不含共享缓存、卷和日志；读取失败为 null。清理接口不需选择团队，构建/部署进行中拒绝操作；先删停止实例，后删无引用镜像，最后按需释放空闲端口。删容器后部署记录保留 `container_removed_at`，删镜像后构建记录保留 `removed_at`，该版本不再可发布或回滚。旧版本日志清空，版本序号不复用。

查询不需选择团队。`days` 取 1–30，默认 7，仅作用于项目的 Traefik PV、去重 IP 哈希数及 5xx；资源字段为当前部署最后一次采样，可为空。平台管理接口 `/console/platform/apps` 不依赖团队选择，仅允许未软删除项目的当前实例；发布中拒绝操作。Builder 核对容器名称、归属、构建和镜像 ID，再按容器 ID 操作；调用结果写入 `superadmin.instance.{action}` 审计。

个人控制接口 `/console/apps` 应携带实例对应的 `X-Team-Id`，同时校验团队、部署人、项目权限和当前版本。非本人或过期版本返回 404，存在排队/发布中版本时拒绝操作。平台角色不扩大这些写权限。原团队部署 API 仍按下方权限矩阵执行。

### 9.1 团队权限矩阵（落地于 `backend/app/core/rbac.py`）


| 权限 | owner | admin | member | viewer |
|---|---|---|---|---|
| `project:read` | ✅ | ✅ | ✅ | ✅ |
| `project:write` | ✅ | ✅ | ✅ | ❌ |
| `deploy:execute` | ✅ | ✅ | ❌ | ❌ |
| `model:admin` | ✅ | ✅ | ❌ | ❌ |
| `skill:write` | ✅ | ✅ | ✅ | ❌ |
| `analytics:read` | ✅ | ✅ | ✅ | ✅（仅概览卡片，见下） |
| `analytics:export` | ✅ | ✅ | ❌ | ❌ |
| `team:manage` | ✅ | ✅ | ❌ | ❌ |

> `analytics:read` 对 viewer 是**受限读**：只能看 `/api/v1/analytics/overview` 与
> `/apps/{id}/scorecard` 的 grade 字段，不能看逐日明细。权限判定函数收 `scope`
> （`summary` / `detail`），viewer 传 `detail` 返回 403 `FORBIDDEN`。

### 9.2 多语言（i18n）约定

**语言是数据，不是枚举**（ADR-015）：支持哪些语言由 `m01_locales` 注册表决定，代码不写死清单。

```
GET /api/v1/i18n/locales
→ {"items":[{"code":"zh-CN","native_name":"简体中文","direction":"ltr","is_default":true},
            {"code":"en","native_name":"English","direction":"ltr"},
            {"code":"vi","native_name":"Tiếng Việt","direction":"ltr"}]}
```

- 前端切换器与 `[locale]` 路由前缀都由这个列表渲染；加语言只需在注册表插一行 + 放一份词典。
- **请求语言**：`?locale=en` 优先，其次 `X-Locale` 头，其次 `Accept-Language`，最后项目/团队/平台默认。
  响应头 `Content-Language` 回显实际使用的语言。
- **可翻译字段用字段映射**：写接口提交 `{"zh-CN":"…","en":"…"}`（`PATCH` 按 key 合并，不整块覆盖）；
  读接口默认返回**已按回退链解析好的字符串**，需要原始映射时传 `?expand=i18n`：

  ```
  GET /api/v1/templates/t1             → {"name":"数据分析系统"}
  GET /api/v1/templates/t1?expand=i18n → {"name_i18n":{"zh-CN":"数据分析系统","en":"Data Insight"}}
  ```

- 回退链：`请求 locale → 项目 locale → 团队默认 → 平台默认 → 映射中任意非空 → [missing:key]`。
- **后端不返回面向用户的本地化文案**：`error.message` 是英文开发者文案（可读、可搜索、进日志），
  用户文案由前端用 `errors.<CODE>` 从 `messages/<locale>.json` 取；新增错误码 = 后端登记 +
  前端补三份翻译（缺翻译回退平台默认并在 dev 打警告）。
- 写入非法/未启用语言 → `422 LOCALE_UNSUPPORTED`；语言代码按 BCP-47（`zh-CN`、`en`、`vi`、未来的 `th`）。
- 日期/数字的格式化在前端（`Intl`），API 永远给 ISO 8601 与原始数值，不给「2026年12月2日」这种字符串。
- 标识符（`slug`、项目名、代码、密钥）**不翻译**，只有展示性文案才用映射。

---

## 10. 请求头与响应头

| 头 | 方向 | 说明 |
|---|---|---|
| `X-Request-Id` | 双向 | 客户端可传，服务端没收到则生成；响应必带 |
| `Idempotency-Key` | 请求 | 见 §5 |
| `If-Match` / `etag` | 请求/响应 | 乐观锁 |
| `X-Team-Id` | 请求（可选） | 用户多团队时指定当前团队；缺省用 primary team |
| `Accept-Language` | 请求（可选） | 见 §9.1；只影响默认语言选择 |
| `X-Locale` | 请求（可选） | 显式指定语言，优先级高于 `Accept-Language` |
| `Content-Language` | 响应（可选） | 实际使用的语言（含生成应用/PRD 等文本接口） |
| `Retry-After` | 响应 | 429/503 |
| `Location` | 响应 | 201/202 |

---

## 11. OpenAPI 与文档

- FastAPI 自动生成：`/api/v1/openapi.json`，Swagger UI `/api/v1/docs`（仅非生产环境默认开放）。
- 每个 Router 必须声明 `tags`（= 模块名，如 `M03 Agent`）与 `summary`（中文一句话）。
- 每个接口必须声明 `response_model` 与错误响应示例。
- CI 校验：OpenAPI 快照 diff，**破坏性变更（删字段/改类型）导致构建失败**。

---

## 12. 限流（Day 26 落地，Day 1 先约定）

| 范围 | 限制 |
|---|---|
| 登录 `/auth/login` | 5 次/分钟/IP，失败 10 次锁 15 分钟 |
| 普通 API | 120 次/分钟/用户 |
| LLM 触发类（`POST /tasks`、`/runs`） | 20 次/分钟/团队 |
| SSE 连接 | 5 个并发/用户 |

---

## 13. 前端调用约定

- 统一封装 `frontend/lib/api.ts`：注入 token、解析错误包、401 自动刷新一次并重放。
- 类型由 OpenAPI 生成（`openapi-typescript`），**不手写重复 DTO**。
- 所有金额/时长展示由前端格式化，接口只给原始数值（分、毫秒、USD 小数）。
