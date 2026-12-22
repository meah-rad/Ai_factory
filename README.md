# AI Software Factory · Agent 应用托管

基于 `codex/61sol` 的 `codex/superadmin-console` 分支。用 Codex、Gemini 等本地 Agent 完成开发，使用 [aifactory-deploy](skills/aifactory-deploy/SKILL.md) 创建团队、创建项目和发布应用。网页只负责查看和管理部署，原有项目、工作区、构建、发布等 API 仍可调用。

| 入口 | 功能与边界 |
| --- | --- |
| 我的部署 | 当前版本由本人发布，且本人仍有该团队的部署权限（owner/admin）。可查看运行状态、访问统计和资源采样，启动、停止或删除自己的实例。 |
| 平台总览 | 仅显式授权的超管可跨团队查看项目和人员，包括未上线项目和未加入团队的账号。可查看 CPU、内存和硬盘占用，启动、停止、重启或删除当前实例，逐项目清理停止实例、历史镜像及闲置端口。可按团队、人员、状态和关键词筛选，不含已软删除的项目。 |

**停止**后可以再次启动。**删除**会移除当前容器及其运行路由，容器可写层数据会丢失；不会删除项目源码、部署历史或释放固定端口。要恢复服务，使用相同项目 ID 重新发布。其他成员成功发布新版本后，个人列表的归属随当前部署人变更。

访问量、独立访客（按 IP 哈希去重）和 5xx 按项目统计最近 24 小时、7 天或 30 天，**只包含经过 Traefik 的请求，不含固定端口直连**。CPU、内存和网络数据为当前版本最近一次容器采样，不是所选时间段的累计值。

## 启动托管平台

面向单机、小团队部署。已有平台请先备份数据库和工作区，保留原 `.env`；不要重新生成已有实例的密钥。新部署的配置、端口及运维说明见 [部署手册](docs/DEPLOYMENT.md)。

### 拉取分支 / Clone the branch

```bash
git clone --branch codex/superadmin-console --single-branch https://github.com/meah-rad/Ai_factory.git
cd Ai_factory
```

```powershell
git clone --branch codex/superadmin-console --single-branch https://github.com/meah-rad/Ai_factory.git
Set-Location .\Ai_factory
```

### 配置 / Configure

```bash
cp .env.example .env
openssl rand -hex 32   # generate values for SECRET_KEY, SANDBOX_TOKEN, BUILDER_TOKEN
```

```powershell
Copy-Item .env.example .env
# Generate secrets with: openssl rand -hex 32
```

在 `.env` 中至少设置：`SECRET_KEY`、`POSTGRES_PASSWORD`、`DATABASE_URL`、`SANDBOX_TOKEN`、`BUILDER_TOKEN` 和可被局域网访问的 `DEPLOY_PUBLIC_HOST`。默认应用端口池为 `14100–16100`。

Set at least `SECRET_KEY`, `POSTGRES_PASSWORD`, `DATABASE_URL`, `SANDBOX_TOKEN`, `BUILDER_TOKEN`, and a LAN reachable `DEPLOY_PUBLIC_HOST` in `.env`. The default application port pool is `14100–16100`.

### 启动前配置超管和时区

在仓库根目录的 `.env` 中手动填写以下配置。已有平台请直接编辑原文件，不要覆盖密钥。

```dotenv
APP_TIMEZONE=UTC
SUPERADMIN_EMAIL=
SUPERADMIN_PASSWORD=
SUPERADMIN_DISPLAY_NAME=
```

- **时区**：默认 `UTC`，上海填 `Asia/Shanghai`，也可使用 `Asia/Ho_Chi_Minh`、`America/New_York` 等 IANA 时区。个人和超管控制台按此显示发布时间和采样时间。数据库、API 时间戳、日志和审计仍统一使用 UTC。沙箱和新发布应用默认使用该时区；应用显式配置的 `TZ` 优先，已有应用需重新发布才能继承变更，镜像需支持对应时区。
- **超管**：填写未注册的邮箱和 12–128 位随机密码（建议用单引号包裹，避免特殊字符被展开）。显示名可选，默认“平台管理员”。邮箱和密码均留空时跳过初始化；缺一项、配置无效或邮箱已属于普通/停用账号时，后端会拒绝启动并提示修正。
- 后端在迁移后、开放登录前创建账号，直接用配置的邮箱和密码登录，无需注册。重复启动不会修改已有超管密码或名称。首次登录成功后，建议清空三个 `SUPERADMIN_*` 值并运行 `docker compose up -d --no-deps --force-recreate backend`，从容器配置移除初始凭据。清空不会撤权，更换邮箱不会删除旧超管。

### 启动 / Start

```bash
docker compose up -d --build
docker compose ps
curl -fsS http://localhost:8000/health
```

```powershell
docker compose up -d --build
docker compose ps
Invoke-WebRequest http://localhost:8000/health
```

宿主机端口在 `.env` 修改：`TRAEFIK_HTTP_PORT=80`、`FRONTEND_PORT=3000`、`BACKEND_PORT=8000`。如需公网访问，参见 [Cloudflare Tunnel 配置](docs/DEPLOYMENT.md#cloudflare)：一个 Tunnel 对接控制台和应用网关，启用 `DEPLOY_URL_MODE=https` 后自动分配应用子域名，无需为每个项目配置 DNS 或开放端口池。

数据库迁移会由 Backend entrypoint 自动执行。平台界面默认是 `http://localhost:3000`；局域网用户访问已部署应用时使用 `http://<DEPLOY_PUBLIC_HOST>:<allocated-port>`，并放行宿主机防火墙的 `14100–16100/TCP`。

Database migrations run automatically from the Backend entrypoint. The platform UI is normally at `http://localhost:3000`; LAN users access a deployed app at `http://<DEPLOY_PUBLIC_HOST>:<allocated-port>`. Allow TCP `14100–16100` through the host firewall.

### 停止与更新 / Stop and update

```bash
docker compose down
git pull origin codex/superadmin-console
docker compose up -d --build
```

```powershell
docker compose down
git pull origin codex/superadmin-console
docker compose up -d --build
```

### 超管实例管理、清理与磁盘占用

升级已有平台时先备份数据库、确认没有在途发布或构建。**Builder、Backend、Frontend 必须一起更新**；可在原 Compose 项目目录先执行 `docker compose build builder backend frontend`，成功后再执行 `docker compose up -d --no-deps builder backend frontend`（依赖服务须已运行），无需先停整个平台。迁移 `0028` 不主动清理任何资源。

- 个人部署与平台总览均显示项目镜像和容器可写层的逻辑大小。镜像按 ID 去重，多个镜像仍可共享层；这不是可回收空间，也不包括数据卷、日志、源码和共享构建缓存。读不到时显示“—”。
- 超管在「平台总览 → 项目 → 管理」可直接启动已停止实例，停止或重启运行中的实例，或删除当前实例。停止、重启和删除需确认。**删除会中断服务且容器可写层数据会丢失**，不删除项目、源码、镜像、部署历史或固定端口；恢复服务需重新部署。未上线或正在发布时不能操作。
- 超管在「平台总览 → 项目 → 清理资源」预览，勾选停止/失败实例，再选择不再使用的镜像；也可批量勾选非当前版本，每次最多 50 项。运行中受保护，当前已停止实例需手动勾选。删除可写层会丢失其中的数据；删除镜像后不能再回滚到该镜像。
- 个人删除仍保留端口。项目没有保留的实例后，超管可单独选择释放端口；下次配置目标或发布时重新分配，访问地址可能变化。不会停止占用端口的其他程序。详见 [运维说明](docs/DEPLOYMENT.md)。

### 用 Agent 发布

1. 在网页注册账号。应用需在容器内监听 `0.0.0.0:8080`。将 `skills/aifactory-deploy` 提供给支持 Skill 的 Agent，也可以直接运行其中的 Python 脚本。
2. 在可信终端设置 `AIFACTORY_URL`（不含 `/api/v1`）和 `AIFACTORY_TOKEN`（登录响应 `tokens.access_token`，默认 15 分钟有效）。不要把密码和令牌发送到对话、写进项目或提交到 Git。以下是本机 PowerShell 示例，远程访问请使用 HTTPS：

```powershell
$env:AIFACTORY_URL = "http://localhost:8000"
$cred = Get-Credential -Message "输入平台注册邮箱和密码"
$body = @{ email = $cred.UserName; password = $cred.GetNetworkCredential().Password } | ConvertTo-Json
try {
    $env:AIFACTORY_TOKEN = (Invoke-RestMethod -Method Post -Uri "$env:AIFACTORY_URL/api/v1/auth/login" -ContentType "application/json; charset=utf-8" -Body $body).tokens.access_token
} finally {
    Remove-Variable body, cred
}
```

3. 在仓库根目录运行以下命令，替换本地应用路径。发布命令按情况**三选一**。首次创建会打印 ID；中途失败请先 `--list` 确认已创建的资源，避免创建重复项目。

```powershell
$publish = ".\skills\aifactory-deploy\scripts\deploy.py"
python $publish --list
# 首次发布，创建团队和项目
python $publish C:\work\my-app --new-team "研发组" --new-project "文档转换"
# 已有团队，创建项目
python $publish C:\work\my-app --team-id <团队UUID> --new-project "文档转换"
# 更新或恢复已有应用，沿用已分配的端口
python $publish C:\work\my-app --team-id <团队UUID> --project-id <项目UUID>
```

也可设置 `AIFACTORY_TEAM_ID` 和 `AIFACTORY_PROJECT_ID` 代替命令行 ID，使用 `--new-*` 前请清除相应变量。脚本会跳过 `.env*`、`.secrets`、常见依赖及构建目录；其余文件须为 UTF-8 文本，每个不超过 3,800,000 字节。只上传确定可以共享的源码目录。上传会覆盖同路径文件，不自动删除平台上多余的文件。使用完成后清除 `AIFACTORY_TOKEN`。

### 已有账号的超管授权和撤销

普通注册、创建团队和升级都**不会**自动获得超管角色。撤销初始化账号的权限前，请先清空上述初始化配置并重建后端容器。迁移 `0027` 为已有账号默认关闭超管权限。由服务器运维核对目标账号邮箱和用户 UUID（本人可通过 `--list` 或 `GET /api/v1/auth/me` 获取 ID）后，在 Compose 项目目录执行：

```bash
# 将 USER_UUID 换成已核实的用户 UUID
docker compose exec backend python -m app.platform.superadmin grant USER_UUID
# 需要撤销时执行
docker compose exec backend python -m app.platform.superadmin revoke USER_UUID
```

授权和撤销在下次请求生效，刷新网页即可更新入口。授权、撤销、读取平台总览、实例管理和资源清理均记录审计。超管不自动加入团队，也不能借平台身份修改项目源码。接口详见 [API 约定 §9.0.16](API_CONVENTIONS.md)。

---

<details>
<summary>原版工作台与后端 API 参考（历史说明，点击展开）</summary>

以下保留原版研发流程与 API 示例。旧页面源文件归档在 `frontend/legacy/`，不再作为网页入口；以下菜单路径不适用于本分支。

## 1. 当前状态

| 阶段 | 天 | 内容 | 状态 |
|---|---|---|---|
| Phase 1 | Day 1–5 | 基础设施（仓库/框架/用户团队/项目/沙箱） | ✅ 已完成 |
| Phase 2 | Day 6–12 | AI 核心引擎（模型/Agent/编排/Skill/工具/开发链路） | ✅ 已完成（Day 12 ✅） |
| Phase 3 | Day 13–19 | 软件生产流水线（工作区/测试/构建/发布/运行/版本） | ✅ 已完成（Day 19 ✅） |
| Phase 4 | Day 20–25 | 团队化与产品化（权限/成本/模板/市场/可视化/迭代） | ✅ 已完成（Day 25 ✅） |
| Phase 5 | Day 26–30 | 稳定性、安全与正式验收 | ✅ 已完成（v1.0.0 🎉） |

当前分支：**`codex/superadmin-console`**（基于 v1.0.0，端口发布改造完成）。发布说明见 [docs/RELEASE_NOTES-v1.0.0.md](docs/RELEASE_NOTES-v1.0.0.md)。

详细日程与验收标准见 [ROADMAP.md](ROADMAP.md)，变更历史见 [CHANGELOG.md](CHANGELOG.md)。

---

## 2. 快速开始 / Quick start

### 前置条件

- Docker Desktop ≥ 4.x（含 Docker Compose v2）+ 至少 8 GB 内存可用
- 空余磁盘 ≥ 20 GB（镜像 + 工作区）

### 启动

```bash
git clone --branch codex/superadmin-console --single-branch https://github.com/meah-rad/Ai_factory.git ai-software-factory && cd ai-software-factory

# 1. 准备环境变量
cp .env.example .env
#    必须修改：POSTGRES_PASSWORD / SECRET_KEY（可用下面命令生成）
#    openssl rand -hex 32

# 2. 启动全部服务
docker compose up -d --build

# 3. 查看状态，等所有服务 HEALTHY
docker compose ps
```

For PowerShell:

```powershell
git clone --branch codex/superadmin-console --single-branch https://github.com/meah-rad/Ai_factory.git ai-software-factory
Set-Location .\ai-software-factory
Copy-Item .env.example .env
docker compose up -d --build
```

### 访问

| 服务 | 地址 | 说明 |
|---|---|---|
| 前端 | http://localhost:3000 | 平台界面 |
| 后端 API 文档 | http://localhost:8000/api/v1/docs | Swagger（开发环境开放） |
| 后端健康检查 | http://localhost:8000/health | 含 DB / Redis 连通性 |

### 验证

```bash
curl -s http://localhost:8000/health | jq
# {"status":"ok","checks":{"database":"ok","redis":"ok"},"version":"1.0.0"}

# 一键自检（31 步：配置 / 七容器 / 文档 / 健康 / 三语页面 / 语言资源 / 分层契约 / 认证权限 / 项目管理 / 工作区与沙箱 / 模型接入 / Agent 框架 / 任务编排（DAG） / Skill 中心 / 工具调用 / 开发流水线 / 工作区可视化 / 测试中心 / 构建系统 / 应用部署 / 运行与使用分析 / 回滚与资源上限 / 端到端生产 / 权限与项目白名单 / 成本与可观测性 / 模板中心 / 应用市场 / 开发可视化与运营看板 / 安全加固 / 异常恢复与备份 / 性能日志与留存）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
```

### 已经可用的接口（Day 27）

```bash
# 注册（首次启动没有任何账号，先注册一个 owner）
curl -s -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"a@example.com","password":"Str0ng-Pass-123","display_name":"Alice","locale":"zh-CN"}'

# 登录 → 拿 access_token / refresh_token
curl -s -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"a@example.com","password":"Str0ng-Pass-123"}'

# 建团队（Bearer 换成上一步的 access_token）
curl -s -X POST http://localhost:8000/api/v1/teams \
  -H "Authorization: Bearer <access_token>" -H "Content-Type: application/json" \
  -d '{"name":"Acme","default_locale":"en"}'

# 我是谁 + 我的团队（前端团队切换器的数据源）
curl -s http://localhost:8000/api/v1/auth/me -H "Authorization: Bearer <access_token>"

# 建项目（可带第一版需求；team 来自 X-Team-Id 头）
curl -s -X POST http://localhost:8000/api/v1/projects \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"name":"客户管理系统","locale":"zh-CN","locales":["zh-CN","en","vi"],
       "tech_stack":{"frontend":"Next.js","backend":"FastAPI"},
       "requirement":"支持客户新增、查询、修改、删除"}'

# 追加一版需求（只追加，不改写历史）
curl -s -X POST http://localhost:8000/api/v1/projects/<project_id>/requirements \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" -d '{"raw_text":"补充：列表要能导出 CSV"}'

# 项目配置（值为 null 表示删除该键）
curl -s -X PATCH http://localhost:8000/api/v1/projects/<project_id>/configs \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" -d '{"values":{"build.args":{"NODE_ENV":"production"}}}'

# 初始化开发工作区（幂等：目录 + git init + .gitignore + 首个提交）
curl -s -X POST http://localhost:8000/api/v1/projects/<project_id>/workspace \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"

# 写文件（可选直接提交）
curl -s -X PUT http://localhost:8000/api/v1/projects/<project_id>/workspace/file \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"path":"app/main.py","content":"print(\"hello\")\n","commit_message":"feat: 入口"}'

# 在沙箱里跑白名单命令（没有 shell；git push 会被拒绝）
curl -s -X POST http://localhost:8000/api/v1/projects/<project_id>/workspace/exec \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" -d '{"argv":["git","status","--porcelain"]}'
```

项目约定：需求是**版本栈**（只追加，`version` 自增），项目删除是**软删除**，归档后只读；
另一个团队的项目一律 404。详见 [API_CONVENTIONS.md](API_CONVENTIONS.md) §9.0.1 与
[ADR-018](docs/architecture/ADR-018-project-requirement-stack.md)。

工作区约定：代码放在命名卷 `aif-workspaces` 的 `<team.slug>/<project.slug>`；所有命令在独立
`sandbox` 容器里执行（backend 不持有 `docker.sock`、不在本地跑子进程），白名单外的命令一律 403，
沙箱不可达时返回 503 而**不降级**。详见 [API_CONVENTIONS.md](API_CONVENTIONS.md) §9.0.2 与
[ADR-019](docs/architecture/ADR-019-workspace-sandbox.md)。

鉴权约定：access 15 分钟失效后用 `POST /api/v1/auth/refresh`（body `{"refresh_token":"..."}`）换新的一对；
refresh 是**一次性**的，旧的重放会让整条会话链失效。详见 [API_CONVENTIONS.md](API_CONVENTIONS.md) §9 与
[ADR-017](docs/architecture/ADR-017-auth-session.md)。

### 配置模型供应商（Day 6）

在界面 `/<locale>/settings/providers` 添加，或用接口：

```bash
# 新增供应商（Key 立即 AES-256-GCM 加密入库，之后只会回显尾 4 位）
curl -s -X POST http://localhost:8000/api/v1/providers \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"name":"DeepSeek 官方","kind":"openai_compatible","base_url":"https://api.deepseek.com/v1",
       "api_key":"sk-…","models":[{"id":"deepseek-chat"}]}'

# 测试连接（返回 200 + {"ok":false} 表示上游有问题，不是平台故障）
curl -s -X POST http://localhost:8000/api/v1/providers/<provider_id>/test \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" -d '{"model":"deepseek-chat"}'

# 近 24 小时计量
curl -s "http://localhost:8000/api/v1/providers/usage?since_hours=24" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
```

- 只支持 **OpenAI 兼容**接口（`/models`、`/chat/completions`）。
- 本机验收用的两个 Key 存在 `.secrets/providers.local.json`（已被 `.gitignore` 忽略，**不要提交、不要贴进文档或截图**）。
- `SECRET_KEY` 更换会让已存 Key 全部不可解，必须重填。
- 上游域名解析出多个 IP 时会逐个尝试（含一个坏 IP 也能通）；若解析结果里**没有**可用节点，
  先用供应商的「固定 IP（可选）」字段 `resolve_ips` 跳过 DNS、直连指定地址（SNI 与证书校验不变，
  清空即恢复 DNS）—— 但先确认主机名是否正确：本机验收的网关 `api.a6api.vip` 是旧入口，
  正确入口是 `https://a6api.vip/v1`。推理模型请给足 `max_tokens`，否则只有推理没有正文。
  详见 [ADR-021](docs/architecture/ADR-021-model-provider-access.md)。

### 配置 Agent（Day 7）

界面在 `/<locale>/settings/agents`：选模板（Planner / Architect / Coder / Tester）→ 绑供应商与模型 → 改 prompt →
保存后直接执行，下方看结构化结果与最近运行。

```bash
# 创建一个 Agent（生成版本 1）
curl -s -X POST http://localhost:8000/api/v1/agents \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"name":"Planner","role":"planner","provider_id":"<provider_id>","model":"deepseek-flash",
       "system_prompt":"你是产品经理……", "output_schema":{"type":"object"}, "max_tokens":2000}'

# 执行（output_schema 非空时 data 是解析后的对象，否则看 text）
curl -s -X POST http://localhost:8000/api/v1/agents/<agent_id>/run \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" -d '{"input":"做一个客户信息管理系统"}'
```

- **行为字段**（prompt / output_schema / 温度 / 上限 / max_steps / skills / tools）改动才产生新版本；
  改名、换供应商、启停不产生版本。运行时锁定当时的版本，改 Agent 不影响正在跑的任务。
- 结构化输出失败返回 422 `AGENT_OUTPUT_INVALID`；若 `details.hint` 提到截断，调大该 Agent 的 `max_tokens`
  （推理模型很常见，`deepseek-flash` 也会消耗推理 tokens）。
- 每次执行（成功或失败）都写 `m03_agent_runs` 并计入 M04 用量，所以 `/providers/usage` 能看到 Agent 花了多少。
  详见 [ADR-022](docs/architecture/ADR-022-agent-definition-versioning.md)。

### 编排一张任务图（Day 9）

界面在 `/<locale>/graphs`：左侧写需求、设置并行度与节点超时，右侧每 4 秒刷新一次，
能看到每个节点的依赖、状态、用了多少 token、花了多久、输出是什么，并可暂停/恢复/重试失败的节点。
「四角色流水线」现在只是**一条线性 DAG 模板**（`planner → architect → coder → tester`）。

```bash
# 按模板建一张线性图（等价于 Day 8 的流水线）
curl -s -X POST http://localhost:8000/api/v1/graphs/from-template \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"input":"做一个客户信息管理系统，支持新增、查询、修改、删除","max_parallelism":2,"step_timeout_seconds":900}'
# → 202 {"graph":{"id":"...","status":"pending","nodes":[...],"edges":[...]}}

# 自定义 DAG：architect 与 coder 并行，tester 等两者（node_key 是图内稳定标识）
curl -s -X POST http://localhost:8000/api/v1/graphs \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"input":"...","nodes":[{"node_key":"planner","agent_id":"<uuid>"},{"node_key":"architect","agent_id":"<uuid>"},{"node_key":"coder","agent_id":"<uuid>"},{"node_key":"tester","agent_id":"<uuid>"}],"edges":[{"from_key":"planner","to_key":"architect"},{"from_key":"planner","to_key":"coder"},{"from_key":"architect","to_key":"tester"},{"from_key":"coder","to_key":"tester"}]}'

# 暂停 / 恢复 / 取消（暂停与取消都在节点边界生效）
curl -s -X POST http://localhost:8000/api/v1/graphs/<id>/pause  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
curl -s -X POST http://localhost:8000/api/v1/graphs/<id>/resume -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"

# 只重试失败的节点（已成功的节点不会重跑）
curl -s -X POST http://localhost:8000/api/v1/graphs/<id>/nodes/<node_id>/retry \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
```

- **依赖语义**：节点就绪 = 所有前驱都 `succeeded`；前驱失败则整图 `failed` 并指出被阻塞的节点。
- **有限并行**：单图 `max_parallelism`（1–8，默认 2），全局同时最多 2 张图；`step_timeout_seconds` 按节点计时，超时归因 `STEP_TIMEOUT`。
- **暂停不打断在跑的节点**，恢复靠执行循环重读状态；**取消也不打断模型调用**（避免半截计费）。
- 后端重启会把 `running/paused/pending` 的图标成 `failed(GRAPH_INTERRUPTED)`，V1.0 不自动续跑——重启时无法确认上一次调用是否已计费。

### 使用 Skill（Day 10）

界面在 `/<locale>/settings/skills`：贴一份 `SKILL.md` 先校验再导入，右侧能看到版本历史、
任一版本原文、发布新版本、启停与「注入预览」（渲染后的完整 prompt 与字符数）。
在 Agent 页勾选已启用的 Skill 即可绑定；用 `check-skills.ps1` 验证时，Skill 正文要求首行输出
`SKILL-OK`，运行结果的 `skills[]` 会记录实际注入的版本与 checksum。

```bash
# 导入（content 是完整 SKILL.md，含 --- front-matter）
curl -s -X POST http://localhost:8000/api/v1/skills \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"content":"---\nkey: prd-writer\nname: PRD Writer\nversion: 1.0.0\ncategory: product\ndescription: 把一句话写成可验收的 PRD\ntags: [prd]\ntools: []\n---\n\n# 工作方式\n\n先复述目标，再列验收标准。\n"}'

# 发布新版本（内容不可变；semver 与 checksum 不能重复）
curl -s -X POST http://localhost:8000/api/v1/skills/<skill_id>/versions \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"content":"<新的 SKILL.md，version 改成 1.1.0>"}'

# 绑定到 Agent（行为字段变化会追加新版本）
curl -s -X PATCH http://localhost:8000/api/v1/agents/<agent_id> \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"skills":["prd-writer"]}'
```

### 使用工具（Day 11）

Agent 的 `tools` 只能选已注册的工具（`GET /api/v1/agents/tools`）：`read_file`、`write_file`、
`list_dir`、`run_command`、`git_status`、`git_diff`、`git_commit`。带工具的 Agent 必须先有项目
（工作区），运行时传 `project_id`；每轮模型可以调用多个工具，上限是 Agent 版本的 `max_steps`。
运行结果里的 `tool_calls[]` 与 `m03_agent_tool_calls` 是同一份审计数据。

```bash
# 看可用工具（未注册的名字创建 Agent 会 422 AGENT_TOOL_UNKNOWN）
curl -s http://localhost:8000/api/v1/agents/tools \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"

# 运行带工具的 Agent：必须在项目里，否则 422 AGENT_PROJECT_REQUIRED
curl -s -X POST http://localhost:8000/api/v1/agents/<agent_id>/run \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"project_id":"<project_id>","input":"在项目根目录创建 hello.txt，内容为 hello，然后 git status"}'
```

工具调用安全边界与 M06 完全一致：相对路径不能越界、命令必须命中沙箱白名单（无 `sh`/`bash`）、
归档项目禁止写与执行；工具的可预期失败会作为 `role=tool` 的文本回给模型，让它自己改路径/命令。

### 使用开发流水线（Day 12）

准备好四个角色（`planner` / `architect` / `coder` / `tester`）的启用 Agent，且 Coder 绑定
`read_file` / `write_file` / `list_dir`；然后给一个项目提需求：

```bash
curl -s -X POST http://localhost:8000/api/v1/dev-runs \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"project_id":"<project_id>","requirement":"做一个客户信息管理系统：客户增删改查、邮箱唯一校验，并写单元测试","max_fix_rounds":1}'

# 轮询（202 之后后台执行）
curl -s http://localhost:8000/api/v1/dev-runs/<run_id> \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
```

判定不靠模型：平台在沙箱里跑 `python -m unittest discover -v`，真实退出码写 `test_exit_code`；
失败会把输出交回 Coder 修，最多 `max_fix_rounds` 轮。前端页面在
`/projects/<project_id>/develop`，项目详情页有入口。详见 [ADR-028](docs/architecture/ADR-028-dev-pipeline.md)。

### 查看与编辑工作区（Day 13）

```bash
# 未提交变更的 diff（path 省略 = 整个工作区；未跟踪文件会合成 new file diff）
curl -s "http://localhost:8000/api/v1/projects/<project_id>/workspace/git/diff?path=app.py" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
```

前端在 `/projects/<project_id>/workspace`：文件树、预览、编辑保存、新建文件、按行着色的 diff、
Git 状态与提交。保存仍走 `PUT /workspace/file`，路径防护与归档只读完全复用。
详见 [ADR-029](docs/architecture/ADR-029-workspace-visualization.md)。

### 运行测试中心（Day 14）

```bash
# 触发一次运行（202；后台执行，最多并行 2 个）
curl -s -X POST http://localhost:8000/api/v1/projects/<project_id>/tests/run \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"

# 运行历史（含解析出的用例）与汇总（通过率 + 趋势）
curl -s "http://localhost:8000/api/v1/projects/<project_id>/tests/runs?limit=20" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
curl -s "http://localhost:8000/api/v1/projects/<project_id>/tests/summary" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
```

平台在项目工作区里跑 `python -m unittest discover -v`，用退出码判定通过；`output` 原样落库
（≤ 200,000 字符），用例解析与归因是派生视图，历史输出可重放。前端页面在
`/projects/<project_id>/tests`，项目详情页有入口。详见 [ADR-030](docs/architecture/ADR-030-test-center.md)。

### 构建镜像（Day 15）

```bash
# 预览 Dockerfile（项目自带优先；否则按技术栈生成，不写盘）
curl -s "http://localhost:8000/api/v1/projects/<project_id>/builds/dockerfile" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"

# 触发构建（202；后台执行；同项目已有 pending/building → 409 BUILD_ACTIVE）
curl -s -X POST "http://localhost:8000/api/v1/projects/<project_id>/builds" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"

# 轮询构建（状态 / 日志 / 镜像 ID / 大小 / 耗时）
curl -s "http://localhost:8000/api/v1/builds/<build_id>" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
```

构建由独立 `builder` 容器执行（唯一持有 `docker.sock` 的服务，backend 不挂 socket）；
镜像 tag 固定 `aifactory/apps/<slug>:v<N>`，版本按项目自增。前端页面在
`/projects/<project_id>/builds`。详见 [ADR-031](docs/architecture/ADR-031-build-system.md)。

### 部署应用（Day 16）

```bash
# 配置部署目标（域名 + 端口；端口首次分配后固定，重新部署复用）
curl -s -X PUT "http://localhost:8000/api/v1/projects/<project_id>/deploy-target" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"app_host":"demo.apps.localhost","env":{"APP_ENV":"prod"}}'

# 部署某个构建（202；后台执行；选最近一次成功构建）
curl -s -X POST "http://localhost:8000/api/v1/projects/<project_id>/deployments" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" -d '{"build_id":"<build_id>"}'

# 轮询部署；停止/启动
curl -s "http://localhost:8000/api/v1/deployments/<deployment_id>" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
curl -s -X POST "http://localhost:8000/api/v1/deployments/<deployment_id>/stop" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"

# 回滚到某个历史版本（202；用旧镜像新建一条 revision=max+1 的部署）
curl -s -X POST "http://localhost:8000/api/v1/deployments/<deployment_id>/rollback" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
```

容器由 `builder` 以固定参数启动（`aif-app-<slug>-vN`，加入 `aif-edge` 网络，并映射 `<host_port>:8080` 到宿主机），
并统一注入 `--memory=23296m --memory-swap=23296m --cpus=10 --pids-limit=512`（Docker VM 的 ~85%，
可用 `DEPLOY_MEMORY_LIMIT / DEPLOY_CPU_LIMIT / DEPLOY_PIDS_LIMIT` 调整）；
`aif-traefik` 监听 80，按 `Host(...)` 路由。Traefik v3.1 的 Docker provider 与 Engine 29 不兼容，
路由由 builder 写入 `aif-traefik-dynamic` 卷的 file provider 配置（`.yml.off` 表示停止）。
部署成功后旧容器与旧路由自动删除；失败会删半成品并恢复旧容器；每日孤儿巡检按
`deployed/pending/deploying` 记录对账（镜像不自动 prune）。
前端页面在 `/projects/<project_id>/deploy`。详见
[ADR-032](docs/architecture/ADR-032-app-deployment.md) 与
[ADR-034](docs/architecture/ADR-034-deploy-rollback-and-resource-limits.md)。

### 端到端生产（Day 19）

```bash
# 一条需求交给流水线：PRD → 任务 → 开发 → 测试 → 构建 → 部署 → 验证（202）
curl -s -X POST "http://localhost:8000/api/v1/projects/<project_id>/production-runs" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"requirement":"做一个返回 Hello 的首页","max_fix_rounds":1}'

# 轮询进度；取消 / 重试
curl -s "http://localhost:8000/api/v1/production-runs/<run_id>" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
curl -s -X POST "http://localhost:8000/api/v1/production-runs/<run_id>/cancel" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
curl -s -X POST "http://localhost:8000/api/v1/production-runs/<run_id>/retry" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
```

流水线新增 M12 只做编排，开发/测试/构建/部署分别复用 M03/M07/M08；后台每段重建
Principal，取消在段边界生效，重试生成新 Run。前端页面在
`/projects/<project_id>/production`。详见 [ADR-035](docs/architecture/ADR-035-production-pipeline.md)。

### 运行监控与使用分析（Day 17）

```bash
# 容器总览（状态 / 重启次数 / CPU / 内存 / 异常）与立即采样
curl -s "http://localhost:8000/api/v1/projects/<project_id>/runtime" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
curl -s -X POST "http://localhost:8000/api/v1/projects/<project_id>/runtime/sample" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"

# 容器日志 / 重启
curl -s "http://localhost:8000/api/v1/deployments/<deployment_id>/logs?tail=200" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
curl -s -X POST "http://localhost:8000/api/v1/deployments/<deployment_id>/restart" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"

# 手动采集 Traefik access.log（owner/admin），再查项目使用量与团队对比
curl -s -X POST "http://localhost:8000/api/v1/analytics/ingest" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
curl -s "http://localhost:8000/api/v1/projects/<project_id>/usage?range=7d" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
curl -s "http://localhost:8000/api/v1/analytics/apps?range=7d" \
  -H "Authorization: Bearer <access_token>" -H "X-Team-Id: <team_id>"
```

采样（30s）与采集/汇总（60s）由 backend 的 lifespan 周期任务执行，不额外起 worker；
IP 只存盐化哈希，UV 为区间内 distinct。前端页面：`/projects/<id>/runtime`、
`/projects/<id>/usage`、`/analytics`。详见 [ADR-033](docs/architecture/ADR-033-runtime-and-analytics.md)。

### 模板中心与应用市场（Day 22/23）

- `GET /templates` 返回 3 个内置模板；`POST /templates/{key}/instantiate` 直接建项目并写入
  8 个文件，`initialize` 把模板套到已有空项目，`copy` 复制成团队模板。详见 [ADR-038](docs/architecture/ADR-038-template-catalog.md)。
- 市场 `POST /market/apps` 上架项目，卡片的人数/评分来自 M11，私有条目只对发布者与 owner/admin 可见；
  `POST /market/apps/{id}/clone` 复制成新项目。详见 [ADR-039](docs/architecture/ADR-039-app-market.md)。

### 安全、恢复与备份（Day 26/27）

- 变更请求统一写审计（`/settings/audit`，team:manage）；登录成功/失败也留痕。
- 工作区路径拒绝 `..`、绝对路径、盘符与符号链接逃逸；应用容器强制
  `--cap-drop ALL --security-opt no-new-privileges:true`。详见 [ADR-041](docs/architecture/ADR-041-security-audit-and-containment.md)。
- 后端重启会把遗留的 graph/dev/production/deploy 标为 `*_INTERRUPTED`，不自动续跑；
  开发运行可 `POST /dev-runs/{id}/retry`。已部署容器异常退出由采样器自动重启（300s 冷却）。
- 数据库备份：`scripts/backup-db.ps1`（custom-format + 校验 + 保留 7 份）；
  `scripts/backup.ps1` 仍做数据库 + 工作区卷的全量备份。详见 [ADR-042](docs/architecture/ADR-042-recovery-and-backup.md)。

</details>

## 3. 仓库结构

```
ai-software-factory/
├── README.md               # 本文件：怎么跑起来
├── ARCHITECTURE.md         # 架构冻结：分层、依赖规则、安全边界
├── MODULES.md              # M01–M12 模块边界契约（拥有表 / 对外接口）
├── API_CONVENTIONS.md      # 接口规范：错误码、分页、鉴权、SSE、i18n
├── ROADMAP.md              # 30 天日程与验收标准
├── CHANGELOG.md
│
├── docs/                   # 需求 / 架构 / 数据库 / API / 安全 / 部署
├── frontend/               # Next.js 管理界面（zh-CN / en / vi 三语）
├── backend/                # FastAPI 模块化单体（M01–M12）
├── agents/                 # 内置 Agent 的 Prompt 与运行配置（数据，不是代码）
├── skills/                 # Skill 规范与示例（SKILL.md）
├── templates/              # 三个内置软件模板
├── sandbox/                # 沙箱镜像与命令白名单
├── builder/                # 构建侧车（唯一持有 docker.sock，固定 argv）
├── deploy/                 # 部署、备份、Traefik 配置
├── tests/                  # 跨模块契约测试
├── docker-compose.yml
└── .env.example
```

---

## 4. 核心文档阅读顺序

1. **[ARCHITECTURE.md](ARCHITECTURE.md)** — 先看懂分层与依赖规则（尤其 §4、§7），否则一定会写出越界代码
2. **[MODULES.md](MODULES.md)** — 动手前确认你要改的东西属于哪个模块、能调谁
3. **[API_CONVENTIONS.md](API_CONVENTIONS.md)** — 加接口前确认命名、错误码、状态码
4. [ROADMAP.md](ROADMAP.md) — 今天该做什么、怎么算做完

面向使用与交付：

- **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)** — 干净主机安装、运维、备份、升级、排障
- **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)** — 角色权限、项目、生产、部署、分析、审计
- **[docs/DEMO.md](docs/DEMO.md)** — 15 分钟演示脚本与话术
- **[docs/RELEASE_NOTES-v1.0.0.md](docs/RELEASE_NOTES-v1.0.0.md)** — V1.0 能力、验收证据与已知限制

---

## 5. 开发流程（每天都要遵守）

单个任务的交付纪律：

1. 读 `ARCHITECTURE.md` 与目标模块在 `MODULES.md` 的定义
2. 写清任务卡：Task ID / 目标 / 所属模块 / 输入 / 输出 / 关联文件 / 验收标准 / 测试要求
3. 先写迁移（若涉及表），再写 repo → service → api
4. 写测试（至少覆盖状态机与权限分支）
5. 自测：`docker compose up -d --build; powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1`
6. 提交：`<type>(<module>): <摘要>`，例 `feat(m02): 项目创建与 slug 唯一校验`
7. 人工验收后才算完成

### 并发开发规则（多 Agent / 多人）

- 一个模块同一时间只有一个 owner；**禁止两个 Agent 改同一文件**
- 分支命名：`feat/m03-task-dag`、`fix/m07-retry-loop`
- 集成通过受控合并，不直接在主分支上跑 Agent

---

## 6. 常用命令

```bash
# 日志
docker compose logs -f backend
docker compose logs -f backend

# 进容器调试
docker compose exec backend bash
docker compose exec postgres psql -U aif -d aifactory

# 数据库迁移（Day 2 起）
docker compose exec backend alembic upgrade head
docker compose exec backend alembic current      # 当前版本
docker compose exec backend alembic check        # 模型与库是否有漂移

# 后端分层契约（core 不依赖业务模块 / 各模块五层 / api 不直连 repo）
docker compose exec backend lint-imports

# 单元测试（176 条：SKILL.md 解析 / 错误码契约 / 工具注册表 / 测试输出解析 / Dockerfile 模板 / 部署请求模型与回滚 / access.log 解析与评分 / 运行异常判据 / 生产流水线 / 权限与项目白名单 / 成本与指标 / 模板与市场 / 恢复与补算；与 CI 同款）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test.ps1

# 数据库备份（Day 27）：custom-format dump + 归档校验，默认保留 7 份
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup-db.ps1

# 全量备份：数据库 + 工作区卷 +（可选）证书，默认保留 14 份
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup.ps1

# 清理开发库：默认只删 @example.com 测试账号，-Full 才清空全部用户/团队
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\reset-dev.ps1 -PruneTestData

# 单独跑认证与权限自检
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-auth.ps1

# 单独跑模型供应商自检（凭据从 .secrets/providers.local.json 读取）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-models.ps1

# 单独跑 Skill 中心自检（含一次真实模型调用）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-skills.ps1

# 单独跑工具调用自检（真实写文件 + git status，含一次模型调用）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-tools.ps1

# 单独跑工作区可视化自检（编辑读回 / diff / 提交后干净 / 团队隔离）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day13.ps1

# 单独跑测试中心自检（真实运行 / 失败归因 / 通过率趋势 / 团队隔离）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day14.ps1

# 单独跑构建系统自检（真实构建镜像 / 版本自增 / 失败收敛 / 团队隔离）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day15.ps1

# 单独跑项目管理 / 工作区与沙箱自检
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-project.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-workspace.ps1

# 改了 sandbox 代码后必须重建并重启（up -d 不会替你换镜像）
docker compose build sandbox && docker compose up -d sandbox
```

**镜像来源**：优先用本机已有镜像；确需拉取时先用 Docker Hub 官方仓库，失败再用华为云 SWR
（`swr.cn-north-4.myhuaweicloud.com/ddn-k8s/docker.io/...`）。`Dockerfile` 的 `FROM` 固定为
本地存在的具体 tag（`python:3.12-slim-bookworm`、`node:22-bookworm-slim`），不用滚动 tag。
见 [ADR-020](docs/architecture/ADR-020-image-source-policy.md)。

# 本地（不走 Docker）跑后端
cd backend && python -m venv .venv && .venv/Scripts/activate
pip install -r requirements.txt && uvicorn app.main:app --reload
```

---
 
## 7. 多语言（i18n）

界面支持 简体中文 / English / Tiếng Việt，语言清单由数据库表 `m01_locales` 决定，
前端不写死任何语言代码。

**URL**：`/zh-CN`、`/en`、`/vi`（`/` 会 307 到默认语言）；切换器会把 `NEXT_LOCALE`
cookie 记住，下次直接进同一语言。

**加一种语言（零代码、零迁移）**：

1. 在 `m01_locales` 插一行（如 `th`，`native_name='ไทย'`，`fallback_code='en'`）；
2. 运行同步脚本，生成前端构建期快照：
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\sync-locales.ps1
   ```
3. 补齐 `frontend/messages/th.json`（key 集合与 `zh-CN.json` 完全一致）；
4. 运行 `scripts\check-i18n.ps1`，再重建前端镜像即可。

**约定**：后端只返回错误码（`LOCALE_UNSUPPORTED` 之类），文案由前端词典 `errors.<CODE>`
解析；可翻译的库内文本用 `*_i18n jsonb` 字段，`translate()` 回退链只在 M01 实现。
细节见 `docs/architecture/ADR-015-i18n-multilingual.md`。

---

## 8. 重要安全提示

- **`builder` 是唯一持有 `docker.sock` 的组件**；`backend`/M12 编排器永不挂载它。
- Agent 生成的代码只在隔离沙箱容器中执行，宿主目录只读写 `WORKSPACE_ROOT` 子路径。
- API Key 加密入库，出参只回 `api_key_last4` / `has_key`，明文不回传。
- 应用容器由 builder 统一注入资源上限与 `--cap-drop ALL --security-opt no-new-privileges:true`，
  backend 不能绕过。
- 访问统计不存明文 IP / 完整 UA / 请求体，只存团队内加盐的 `ip_hash`（ADR-016）。
- 内网部署默认自签证书（内网域名 + 自建 CA），80 只做跳转，不启用 HSTS；证书随数据库一起备份（ADR-026）。
- 身份体系当前为邮箱自注册，飞书登录按「身份映射表 + 身份提供方」增量接入，不改现有 JWT（ADR-026）。
- 详见 `ARCHITECTURE.md` §7。

---

## 9. 文档与交付物清单（V1.0.0）

- [x] 可运行平台（Docker Compose）
- [x] 架构 / 模块 / 接口文档
- [x] 数据库迁移文件（`0001`–`0025`，`alembic check` 无漂移）
- [x] API 文档（运行中的 Swagger + `docs/openapi.json` 导出）
- [x] Skill 示例、Agent 示例（`scripts/check-*.ps1` 中的真实配置）
- [x] 三个软件模板（CRUD 管理后台 / 数据洞察 / 内部工具）
- [x] 用户使用说明、运维说明（`docs/USER_GUIDE.md`、`docs/DEPLOYMENT.md`）
- [x] 使用统计与运营看板说明（ADR-016 / ADR-037 / `docs/USER_GUIDE.md`）
- [x] 演示案例（`docs/DEMO.md`）
- [x] 发布说明与 tag（`docs/RELEASE_NOTES-v1.0.0.md`、`v1.0.0`）

持续集成：`.github/workflows/ci.yml` 在 push / PR 时跑后端 `lint-imports` + `pytest`、
前端 `npm run typecheck` + `npm run build`。
