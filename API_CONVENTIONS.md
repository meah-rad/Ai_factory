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
| 通用 | `RATE_LIMITED` | 429 | 限流 |
| 通用 | `INTERNAL_ERROR` | 500 | 未预期异常 |
| 通用 | `DEPENDENCY_UNAVAILABLE` | 503 | DB/Redis/上游不可用 |
| 通用 | `RESOURCE_VERSION_CONFLICT` | 409 | 乐观锁冲突 |
| M01 | `AUTH_INVALID_CREDENTIALS` | 401 | 邮箱或密码错 |
| M01 | `AUTH_TOKEN_EXPIRED` | 401 | access token 过期 |
| M01 | `AUTH_REFRESH_REVOKED` | 401 | refresh 已失效 |
| M01 | `TEAM_MEMBER_EXISTS` | 409 | 成员已存在 |
| M01 | `TEAM_ROLE_INSUFFICIENT` | 403 | 角色不足 |
| M02 | `PROJECT_NOT_FOUND` | 404 | |
| M02 | `PROJECT_SLUG_TAKEN` | 409 | 团队内 slug 重复 |
| M02 | `PROJECT_ARCHIVED` | 409 | 已归档，不可写 |
| M03 | `TASK_INVALID_TRANSITION` | 409 | 状态机非法迁移 |
| M03 | `AGENT_BUDGET_EXCEEDED` | 422 | 步数/token/超时超限 |
| M03 | `AGENT_RUN_FAILED` | 500 | 执行失败（细节在 run 里） |
| M03 | `TASK_DEPENDENCY_UNMET` | 409 | 依赖未完成 |
| M04 | `MODEL_UPSTREAM_FAILED` | 502 | 供应商调用失败 |
| M04 | `MODEL_NOT_CONFIGURED` | 409 | 无可用模型 |
| M04 | `PROVIDER_KEY_INVALID` | 422 | 密钥校验失败 |
| M05 | `SKILL_MANIFEST_INVALID` | 422 | SKILL.md 解析失败 |
| M05 | `SKILL_VERSION_CONFLICT` | 409 | 版本内容被改（应新建版本） |
| M06 | `WORKSPACE_PATH_ESCAPE` | 400 | 路径越界 |
| M06 | `WORKSPACE_COMMAND_DENIED` | 403 | 命令不在白名单 |
| M06 | `SANDBOX_UNAVAILABLE` | 503 | 沙箱启动失败 |
| M07 | `TEST_RUN_FAILED` | 500 | 测试执行异常 |
| M07 | `FIX_ATTEMPTS_EXHAUSTED` | 409 | 修复次数用尽 |
| M08 | `IMAGE_BUILD_FAILED` | 500 | 构建失败 |
| M08 | `DEPLOY_PORT_EXHAUSTED` | 409 | 端口池耗尽 |
| M08 | `DEPLOY_START_FAILED` | 500 | 容器启动失败 |
| M09 | `DEPLOYMENT_NOT_RUNNING` | 409 | 未运行，无法取日志/指标 |
| M10 | `TEMPLATE_NOT_FOUND` | 404 | |
| M10 | `MARKET_APP_NOT_PUBLISHED` | 404 | |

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

| 权限 | owner | admin | member | viewer |
|---|---|---|---|---|
| `project:read` | ✅ | ✅ | ✅ | ✅ |
| `project:write` | ✅ | ✅ | ✅ | ❌ |
| `deploy:execute` | ✅ | ✅ | ❌ | ❌ |
| `model:admin` | ✅ | ✅ | ❌ | ❌ |
| `skill:write` | ✅ | ✅ | ✅ | ❌ |
| `team:manage` | ✅ | ✅ | ❌ | ❌ |

---

## 10. 请求头与响应头

| 头 | 方向 | 说明 |
|---|---|---|
| `X-Request-Id` | 双向 | 客户端可传，服务端没收到则生成；响应必带 |
| `Idempotency-Key` | 请求 | 见 §5 |
| `If-Match` / `etag` | 请求/响应 | 乐观锁 |
| `X-Team-Id` | 请求（可选） | 用户多团队时指定当前团队；缺省用 primary team |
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
