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

### 2.3 启动

```bash
docker compose up -d --build
```

首次启动会：

1. 构建 backend / frontend / builder / sandbox 镜像；
2. 启动 PostgreSQL、Redis；
3. 后端 entrypoint 自动执行 `alembic upgrade head`（空库直接到最新迁移）；
4. 启动 Traefik、builder、backend、frontend。

检查：

```bash
docker compose ps
curl -fsS http://localhost:8000/health
```

期望 7 个容器均为 `healthy`，健康检查返回 `database: ok`。

### 2.4 首次登录

在 `http://localhost:3000` 注册。注册用户默认为普通账号，创建团队后是该团队 owner，不是平台超管。服务启动时自动应用迁移 `0027`。授权前由运维核对账号和用户 UUID；`--list` 显示当前用户 ID。在宿主机上执行：

```bash
docker compose exec backend python -m app.platform.superadmin grant USER_UUID
# 撤销时：
docker compose exec backend python -m app.platform.superadmin revoke USER_UUID
```

超管刷新后可切换到只读「平台总览」，查看所有团队、账号及未软删除项目。超管身份不绕过原团队写权限。授权、撤销与读取总览均写审计。

---

## 3. 发布第一个应用

本分支由本地 Agent 通过 [发布 Skill](../skills/aifactory-deploy/SKILL.md) 调用后端，不需要先配置平台模型或网页工作台。参照 [README](../README.md) 用登录令牌设置 `AIFACTORY_URL`、`AIFACTORY_TOKEN`，再执行：

```bash
python skills/aifactory-deploy/scripts/deploy.py --list
python skills/aifactory-deploy/scripts/deploy.py /path/to/app --new-team '研发组' --new-project '文档转换'
```

在「我的部署」查看本人发布且仍有部署权限的当前应用。停止可以再启动；删除会移除容器及路由，保留源码、历史和端口，需要使用原项目 ID 重新发布。访问统计不含固定端口直连，资源数据来自最近的容器采样。

部署后以 API 返回的 `url` 访问：`http://<DEPLOY_PUBLIC_HOST>:<host_port>`。应用的 `app_host` / Traefik 域名仍保留用于内部与兼容路由。

Use the `url` returned after deployment: `http://<DEPLOY_PUBLIC_HOST>:<host_port>`. The `app_host` / Traefik hostname remains available for internal and compatibility routing.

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
