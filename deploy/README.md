# deploy/ — 平台部署、备份、路由

## 现状（Day 1）

平台自身就是仓库根的 `docker-compose.yml`：

```bash
cp .env.example .env      # 改掉 POSTGRES_PASSWORD / SECRET_KEY
docker compose up -d --build
docker compose ps         # 期望 4 个服务全部 (healthy)
```

## 计划中的内容

```
deploy/
├── backup/           # Day 27：pg_dump 全量 + 保留策略
├── traefik/          # Day 16：动态路由、TLS、用户应用 label 约定
├── compose/
│   ├── platform.yml  # 平台（生产用，与根 compose 同源）
│   └── app.tpl.yml   # 用户应用模板（deploy-service 渲染）
└── systemd/          # 可选：宿主开机自启
```

## 部署拓扑（ARCHITECTURE §3.2 / §8）

| 组件 | 端口 | 网络 |
|---|---|---|
| `frontend` | 3000 → 宿主 | edge |
| `backend` | 8000 → 宿主 | edge + internal |
| `postgres` / `redis` | 不发布 | 仅 internal |
| `traefik` | 80/443 | edge |
| 用户应用 | 从 `APP_PORT_RANGE` 分配 | 独立 compose project |

## 安全提醒

`deploy-service`（Day 16）是**唯一**持有 `/var/run/docker.sock` 的组件。
在那之前，平台里没有任何组件能操作 Docker —— 这是刻意的，宁可暂时没有功能，
也不要先给 backend 挂上 socket 再"以后收紧"。
