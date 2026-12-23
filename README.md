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

## 原版工作台与后端 API 参考

原版工作台、后端 API、仓库结构、开发流程与交付物清单已统一归档，请查看：[历史工作台与项目文档](docs/legacy-workbench-api.md)。
