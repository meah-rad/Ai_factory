# 部署手册（codex/superadmin-console） / Deployment guide (codex/superadmin-console)

本文覆盖从干净 Docker 主机启动当前分支、发布第一个应用、局域网访问、运维、备份、升级与排障。

This guide covers starting the current branch on a clean Docker host, publishing an application, LAN access, operations, backups, upgrades, and troubleshooting.

- 适用分支：`codex/superadmin-console`
- Branch: `codex/superadmin-console`
- 默认拓扑：单机 Docker Compose，7 个常驻服务
- 默认平台入口：`http://localhost:3000`；Traefik 入口：`http://localhost`（80 端口）
- Default platform UI: `http://localhost:3000`; Traefik entrypoint: `http://localhost` (port 80)

---

## 1. 前置条件

| 项目 | 最低 | 建议 |
| --- | --- | --- |
| CPU | 4 vCPU | 8 vCPU |
| 内存 | 8 GiB | 16 GiB |
| 磁盘 | 40 GiB 可用 | 100 GiB SSD |
| Docker | Engine 24+ / Desktop 4.20+ | 最新稳定版 |
| Compose | v2.20+（`docker compose`） | 最新稳定版 |

需要空闲端口：

- `80`：Traefik（可用 `TRAEFIK_HTTP_PORT` 改）
- `14100-16100`：托管应用宿主机端口；局域网访问还需允许该端口范围通过 Windows/Linux 防火墙
- `8000`：后端 API（可用 `BACKEND_PORT` 改）
- `3000`：前端（可用 `FRONTEND_PORT` 改）

> Windows 上如果 80 被 IIS/系统占用，把 `TRAEFIK_HTTP_PORT` 改为 `8080`，之后入口是 `http://localhost:8080`。

---

## 2. 安装

### 2.1 取得代码

```bash
git clone --branch codex/superadmin-console --single-branch https://github.com/meah-rad/Ai_factory.git aifactory
cd aifactory

# Clone the codex/superadmin-console branch
```

### 2.2 生成配置

```bash
cp .env.example .env
```

至少修改以下配置（其余保持默认即可）：

Set the following values at minimum:

```dotenv
SECRET_KEY=<openssl rand -hex 32 生成>
POSTGRES_PASSWORD=<强密码>
DATABASE_URL=postgresql+asyncpg://aif:<同一个强密码>@postgres:5432/aifactory
```

可选：

```dotenv
APP_VERSION=1.0.0
TRAEFIK_HTTP_PORT=80
BACKEND_PORT=8000
FRONTEND_PORT=3000
DEPLOY_PORT_START=14100
DEPLOY_PORT_END=16100
DEPLOY_PUBLIC_HOST=192.168.1.10
# Use the host LAN IP or DNS name; do not leave localhost for LAN users.
DEPLOY_MEMORY_LIMIT=23296m
DEPLOY_CPU_LIMIT=10
METRICS_ENABLED=true
TRAEFIK_LOG_ALERT_BYTES=50000000
```

> `.env` 已在 `.gitignore` 中，不要提交。`BUILDER_TOKEN`、`SECRET_KEY` 等密钥只保存在本机。

<a id="cloudflare"></a>

### 2.2.1 可选：Cloudflare Tunnel 自动代理

**一个 Tunnel、两条回源规则**。示例假定 cloudflared 运行在 Docker 所在的 Windows 宿主机，控制台用 `console.example.com`，托管应用使用独立的 `example.net` 域。把示例替换成自己在同一 Cloudflare 账户管理的域名。仅需代理应用时，省略控制台规则及其 DNS，平台仍可从本机访问。

```dotenv
# 在原有 .env 中修改对应键，不要覆盖密钥或重复定义
TRAEFIK_HTTP_PORT=8088
FRONTEND_PORT=13000
BACKEND_PORT=18000
HOST_BIND_IP=127.0.0.1
DEPLOY_URL_MODE=https
DEPLOY_BASE_DOMAIN=example.net
ENVIRONMENT=production
DEBUG=false
```

- 端口可自选，避免重复、被占用或与应用端口池重叠。三个变量只控制宿主机映射；容器内仍是 80、3000、8000。保留 `API_BASE_URL=http://backend:8000` 和 `NEXT_PUBLIC_API_BASE_URL=/api/v1`。旧模板的 `BASE_DOMAIN` 不生效，请使用 `DEPLOY_BASE_DOMAIN`。
- `HOST_BIND_IP` 留空保持 Docker 默认监听；填 `127.0.0.1` 限制三个入口和**以后新建**的应用容器仅在本机发布，局域网无法直连。已有应用的端口绑定不变，注意防火墙限制。若 cloudflared 也运行在容器内，127.0.0.1 指它自己，应另行规划容器网络和可达的源地址。
- 使用应用专用域，避免把已有业务子域交给通配规则。若只用一个域，可用 `console.example.net` 加 `*.example.net`，精确规则放前面；不可信应用建议另用独立注册域。常规全托管区域的 Universal SSL 通常只覆盖根域和一级子域，`*.apps.example.net` 需要另行确认边缘证书。

**一次性设置**：创建 Tunnel，在 DNS 中为控制台和应用通配域分别配置已代理的 CNAME，目标都是 `<隧道 UUID>.cfargotunnel.com`。若使用控制台托管的 Tunnel，设置下列两条域名到 HTTP 服务的映射，并确认 DNS 已创建，不要重复添加。应用规则不要设置固定 HTTP Host Header，Traefik 需要原始域名。若使用本地管理的 Tunnel，在原配置文件保留 tunnel 和 credentials-file，按下面示例设置 ingress（不是 .env 内容）：

```yaml
ingress:
  - hostname: console.example.com
    service: http://127.0.0.1:13000
  - hostname: "*.example.net"
    service: http://127.0.0.1:8088
  - service: http_status:404
```

平台域名包含同源的 `/api/v1/*`，Agent 设置 `AIFACTORY_URL=https://console.example.com`，无须单独公开后端。不要将数据库、Redis、Builder、沙箱、应用端口池等对外开放。控制台包含注册接口，公网开放前应限制访问；如启用 Cloudflare Access，Agent 也须通过其验证（当前 Skill 只发送平台令牌）。通配域意味着新发布的应用可能公开访问，请先配置应用鉴权或访问策略，检查已有路由。共享 Docker 网络不提供不可信多租户隔离。

**应用与验证**：按下一节构建并启动服务。只改端口可用 `docker compose up -d` 应用映射；升级本次代码须重建 Builder、Backend 和 Frontend。重建网关时现有域名访问可能短暂中断。新项目首次发布不传 `--host`；平台自动生成 `https://app-<项目 UUID 去掉连字符>.example.net`，Traefik 根据 Host 转发到对应容器的 8080，停止/启动/移除时同步路由。无需逐项目操作 DNS 或向平台提供 Cloudflare API Token。固定宿主端口仍会分配。

切换模式不会重写旧部署。旧目标与新域不匹配时，发布或回滚将被拒绝。确认允许公开该项目后，用当前本地源码、原团队和项目 ID 执行一次迁移（会重新构建发布）：

```bash
python skills/aifactory-deploy/scripts/deploy.py /path/to/app --team-id TEAM_UUID --project-id PROJECT_UUID --auto-host
```

发布成功后，先用实际分配的域名在宿主机检查路由，再访问返回的 HTTPS 地址验证 DNS、证书和隧道。直接访问网关 IP 未带正确 Host 时返回 404 是正常的。发布成功不代表公网链路已通过验证。

```powershell
curl.exe -i -H "Host: app-<项目ID>.example.net" http://127.0.0.1:8088/
# 下列命令仅用于本地管理的 cloudflared 配置
cloudflared tunnel ingress validate
cloudflared tunnel ingress rule https://app-test.example.net
```

Cloudflare 官方参考：[Tunnel 规则](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/local-management/configuration-file/) · [DNS 指向 Tunnel](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/routing-to-tunnel/dns/) · [通配 DNS](https://developers.cloudflare.com/dns/manage-dns-records/reference/wildcard-dns-records/) · [证书范围](https://developers.cloudflare.com/ssl/edge-certificates/universal-ssl/) · [普通代理端口](https://developers.cloudflare.com/fundamentals/reference/network-ports/)

### 2.3 启动

启动前在根目录的 `.env` 中手动配置。已有部署请保留原文件的其他设置：

```dotenv
APP_TIMEZONE=UTC
SUPERADMIN_EMAIL=
SUPERADMIN_PASSWORD=
SUPERADMIN_DISPLAY_NAME=
```

- `APP_TIMEZONE` 使用 IANA 名称，如 `Asia/Shanghai`。默认 UTC。控制台按配置显示时间，数据库、接口时间戳和审计日志仍使用 UTC。修改后用 `docker compose up -d` 更新服务，仅重启不会重新加载配置。沙箱和新发布应用默认继承，项目自身的 `TZ` 优先，已部署容器需重新发布。
- 超管邮箱和密码同时留空则跳过。使用未注册的邮箱、12–128 位随机密码（推荐单引号包裹），显示名可选。缺项、格式错误或与普通/停用账号冲突时后端拒绝启动。新邮箱会创建另一个超管，不会替换或撤销之前的账号。

```bash
docker compose up -d --build
```

首次启动会：

1. 构建 backend / frontend / builder / sandbox 镜像；
2. 启动 PostgreSQL、Redis；
3. 后端 entrypoint 自动执行 `alembic upgrade head`（空库直接到最新迁移），按配置初始化超管并记录审计；
4. 启动 Traefik、builder、backend、frontend。

检查：

```bash
docker compose ps
curl -fsS http://localhost:8000/health
```

期望 7 个容器均为 `healthy`，健康检查返回 `database: ok`。

### 2.4 首次登录

如已配置超管，在 `http://localhost:3000` 直接登录，不需要注册。重启不会重置密码或显示名。建议登录后清空 `.env` 的三项 `SUPERADMIN_*` 并执行 `docker compose up -d --no-deps --force-recreate backend`，移除容器里的初始凭据，账号和权限保留。撤销该账号前请先完成此步骤。

普通用户在 `http://localhost:3000` 注册。注册用户默认为普通账号，创建团队后是该团队 owner，不是平台超管。服务启动时自动应用迁移至 `0028`。授权前由运维核对账号和用户 UUID；`--list` 显示当前用户 ID。在宿主机上执行：

```bash
docker compose exec backend python -m app.platform.superadmin grant USER_UUID
# 撤销时：
docker compose exec backend python -m app.platform.superadmin revoke USER_UUID
```

超管刷新后可切换到「平台总览」，查看所有团队、账号及未软删除项目。跨团队写操作限于当前实例管理和项目资源清理，不授予团队角色。授权、撤销、读取总览、实例管理与清理均写审计。

**实例管理与项目清理（迁移 0028）**：需要同时更新 Builder、Backend 和 Frontend。更新前备份数据库、重要镜像与容器中的业务数据，等待构建和发布完成。先单独构建三个服务，成功后再更新容器。旧版 Builder 无法核验磁盘、清理和新端口分配；如果构建拉取基础镜像失败，请先修复镜像源，不要跳过 Builder。

「平台总览 → 项目 → 管理」支持启动、停止、重启、删除当前实例；停止、重启、删除时请核对团队、项目和端口。删除可中断运行中的服务并丢失容器可写层数据，保留源码、镜像、部署历史和固定端口。查询审计项 `superadmin.instance.start/stop/restart/delete` 可核对操作结果。无法核实构建、镜像 ID 或容器归属时拒绝操作。

1. 项目行显示 CPU、内存的最近采样，以及当前及历史镜像和容器可写层的逻辑大小。共享镜像层并非独占空间，数据卷、源码、日志和 BuildKit 缓存不在统计或 Docker 清理范围内。
2. 点击「清理资源」核对团队、项目 ID、部署版本与镜像 tag。停止实例可删除；使用同一镜像的多次部署需一起移除或分批先清实例。批选不包含当前版本。未检测到的条目会再次核实，已不存在的只清理版本日志并标记；保留版本序号、审计与使用统计。删除后不能恢复可写层或回滚到已移除的镜像。
3. 如不再需要固定地址，勾选释放端口。保留当前实例、存在活动发布、端口仍被 Docker 绑定或检查失败时不释放。下次分配会跳过平台已预留及 Docker 已绑定端口；宿主机非 Docker 程序的监听请另行检查。清理不删除部署配置或数据卷，也不执行全局 prune。
4. 部分成功时核对结果和审计项 `superadmin.cleanup`，刷新预览再重试。Docker 删除不可由数据库事务回滚。清理后如需降级旧版，先还原清理前的备份。

---

## 3. 发布第一个应用

本分支由本地 Agent 通过 [发布 Skill](../skills/aifactory-deploy/SKILL.md) 调用后端，不需要先配置平台模型或网页工作台。参照 [README](../README.md) 用登录令牌设置 `AIFACTORY_URL`、`AIFACTORY_TOKEN`，再执行：

```bash
python skills/aifactory-deploy/scripts/deploy.py --list
python skills/aifactory-deploy/scripts/deploy.py /path/to/app --new-team '研发组' --new-project '文档转换'
```

在「我的部署」查看本人发布且仍有部署权限的当前应用。停止可以再启动；删除会移除容器及路由，保留源码、历史和端口，需要使用原项目 ID 重新发布。访问统计不含固定端口直连，资源数据来自最近的容器采样。

部署后以 API 返回的 `url` 访问。HTTPS 模式见[自动代理](#cloudflare)，默认端口模式为：`http://<DEPLOY_PUBLIC_HOST>:<host_port>`。应用的 `app_host` / Traefik 域名仍保留用于内部与兼容路由。

Use the `url` returned after deployment. In default port mode: `http://<DEPLOY_PUBLIC_HOST>:<host_port>`. The `app_host` / Traefik hostname remains available for internal and compatibility routing.

---

## 4. 日常运维

### 4.1 查看状态与日志

```bash
docker compose ps
docker compose logs -f --tail=200 backend
docker compose logs -f --tail=100 traefik
```

平台指标（Prometheus 文本格式）：

```bash
curl -s http://localhost:8000/metrics
```

包含容器实时 CPU/内存、模型 24h 请求/tokens/成本、Traefik 访问日志大小与解析错误。

### 4.2 重启与升级

```bash
# 改代码后
git pull
docker compose build backend frontend builder
docker compose up -d
```

只重启后端：

```bash
docker compose restart backend
```

升级前请先备份数据库。

### 4.3 备份与恢复

备份（生成压缩 dump 并校验可读，默认保留 7 份）：

```bash
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup-db.ps1
```

产物在 `backups/aifactory-<UTC>.dump`。

恢复（会覆盖当前库，务必先停业务写入）：

```bash
docker compose stop backend frontend
docker compose exec -T postgres pg_restore -U aif -d aifactory --clean --if-exists < backups/aifactory-YYYYMMDDTHHMMSSZ.dump
docker compose start backend frontend
```

### 4.4 日志轮转

Traefik access log 由平台轮转（copy-truncate，保留 5 份）：

```bash
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\rotate-traefik-log.ps1
```

`/metrics` 的 `aif_traefik_access_log_alert` 在超过 `TRAEFIK_LOG_ALERT_BYTES` 时为 1，可用于告警。

### 4.5 数据保留

团队 owner/admin 可调用：

```bash
POST /api/v1/analytics/retention
{ "days": 90 }
```

删除早于 N 天的访问事件（默认 30 天），返回删除行数与截止时间。

---

## 5. 干净安装验收（可选）

仓库提供一键隔离验收：不碰现有数据，启动独立栈（独立容器/卷/网络/端口），从零注册到生产一个应用，结束后自动清理。

```bash
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\clean-deploy-acceptance.ps1
```

默认使用端口 `8088 / 18000 / 13000 / 9200-9299`，项目名 `farchclean`；这些端口只属于隔离验收测试栈，不是正式应用端口池。失败时加 `-KeepStack` 保留现场。

---

## 6. 排障

| 现象 | 排查 |
| --- | --- |
| `docker compose ps` 有容器 unhealthy | `docker compose logs <service>`；后端多为数据库连接或迁移失败 |
| 后端启动报迁移错误 | 确认 `DATABASE_URL` 与 `POSTGRES_*` 密码一致；空库可 `docker compose down -v` 后重来（会清数据） |
| 页面 502 / 应用打不开 | `docker compose logs traefik`；确认应用容器在 `aif-edge` 网络、路由文件已在 `/traefik/dynamic` |
| 构建镜像失败 | 看 builder 日志与工作区 `requirements.txt`；模板应用应只依赖标准库 |
| 模型 403 / 401 | 供应商 Key 无权使用该模型，或 base URL 不对；在 `研发资源 → 模型服务` 测试 |
| 部署端口耗尽 | 每个项目的宿主机端口在 `DEPLOY_PORT_START/END` 范围内固定分配；范围耗尽时扩大范围并允许宿主机防火墙入站端口 |
| `permission denied /var/run/docker.sock` | builder 需要挂载 Docker socket；Linux 下确认运行用户属于 docker 组 |
| 磁盘增长快 | 镜像不会自动删除；`docker image prune` 前先确认没有历史版本需要回滚 |

---

## 7. 安全默认值

- 应用容器自动加 `--cap-drop ALL`、`--security-opt no-new-privileges`、内存/CPU/PIDs 上限，接口不可绕过。
- 沙箱容器只读根文件系统、无 Docker socket。
- PostgreSQL/Redis 不对宿主机暴露端口。
- 供应商 API Key 加密存储，读取接口只返回末四位。
- 所有变更请求写审计日志（`团队与安全 → 审计日志`，需 `team:manage`）。

---

## 8. 升级到后续版本

1. 备份数据库与 `.env`。
2. `git fetch --tags && git checkout <新 tag>`。
3. `docker compose build && docker compose up -d`（entrypoint 自动迁移）。
4. 若需回退：`git checkout <旧 tag>`，`docker compose up -d --build`；数据库迁移默认向前，回退前请用备份恢复。

平台级镜像 tag 只用于平台自身发版；用户应用的版本由部署历史与"回滚到此版本"管理。
