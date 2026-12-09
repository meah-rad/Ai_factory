# deploy/ — 平台部署、备份、路由

## 现状（Day 16）

平台自身就是仓库根的 `docker-compose.yml`，共七个服务（backend / frontend / postgres / redis / sandbox / builder / traefik）：

```bash
cp .env.example .env      # 改掉 POSTGRES_PASSWORD / SECRET_KEY / BUILDER_TOKEN
docker compose up -d --build
docker compose ps         # 期望 7 个服务全部 (healthy)
```

用户应用：项目页「部署」→ builder 在 `aif-edge` 网络启动 `aif-app-<slug>-v<N>` 容器并写入 Traefik 动态路由。应用容器不映射宿主机端口，Traefik 通过容器 DNS 转发到容器 `:8080`。访问地址是 `http://<app_host>`（默认 `apps.localhost`）。
内网部署时把 `.env` 的 `DEPLOY_BASE_DOMAIN` 换成内网域名，并在 DNS 上
把 `*.apps.<内网域名>` 指到本机即可；TLS 建议在 Traefik 前面加一层反向代理
（见 ADR-026 / ADR-032）。

## 目录

```
deploy/
├── traefik/dynamic.yml  # 不用 Docker provider 时的等价路由（参考）
├── backup/              # 计划：pg_dump + 保留策略（scripts/backup.ps1 已可用）
├── compose/
│   ├── platform.yml     # 计划：生产用平台 compose（与根 compose 同源）
│   └── app.tpl.yml      # 计划：用户应用模板（当前由 builder 直接 docker run）
└── systemd/             # 可选：宿主开机自启
```

## 部署拓扑（ARCHITECTURE §3.2 / §8）

| 组件 | 端口 | 网络 |
|---|---|---|
| `frontend` | 3000 → 宿主 | edge |
| `backend` | 8000 → 宿主 | edge + internal |
| `postgres` / `redis` | 不发布 | 仅 internal |
| `builder` | 8200（内网） | internal |
| `traefik` | 80（`TRAEFIK_HTTP_PORT`） | edge |
| 用户应用 | 不发布宿主端口；容器 8080 由 Traefik 访问 | edge（`aif-edge`） |

## 安全提醒

`builder` 是**唯一**持有 `/var/run/docker.sock` 的组件；backend 只通过
`http://builder:8200` + `X-Builder-Token` 调用它，且 builder 只接受
`/workspaces` 下的构建上下文与 `aif-app-*` 容器名。不要给 backend 挂 socket。
