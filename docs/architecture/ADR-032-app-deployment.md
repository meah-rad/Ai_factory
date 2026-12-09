# ADR-032 应用部署：一个项目一个目标，builder 负责容器，Traefik file provider 兜底

- 状态：已采纳（Day 16）
- 日期：2026-12-04
- 相关：ADR-026（内网/证书）、ADR-031（构建系统）、`docker-compose.yml`、`builder/server.py`、`deploy/`

## 背景

Day 15 已经能把项目构建成镜像（`aifactory/apps/<slug>:vN`）。Day 16 要回答：
构建之后怎么变成**可访问的服务**，并且在内网、自签证书、单机 Docker 的前提下可交付。

约束：

1. backend 不持有 `docker.sock`（ADR-031）；只有 builder 能操作 Docker。
2. 本机是 Docker Engine 29（最低 API 1.44），本地镜像里只有 `traefik:v3.1`；
   该版本的 Docker provider 使用 API 1.24，直接报 `Error response from daemon:`，
   且镜像仓库镜像不可用、拉不到更高版本 Traefik。
3. 单机，不做 Kubernetes，也没有云负载均衡；端口、域名、容器生命周期都要平台自己管。
4. 一个项目同一时间只跑一个版本，历史版本要留档（Day 18 回滚要用）。

## 决策

### 1. 数据模型：目标（target）与部署（deployment）分离

- `m08_deploy_targets`：一个项目一条。保存 `app_host`、`host_port`（14100–16100，首次分配后固定）与容器内 `port`（默认 8080）、
  `env`、`image_ref`、`last_deployment_id`、`last_deployed_at`。`app_host` 全局唯一，
  端口全局唯一分配。
- `m08_deployments`：每次上线一条。`revision` 按项目自增，记录 `image_ref`、`container_name`、
  `port`、`url`、`status`（pending/deploying/deployed/failed/stopped）、`log`、`error_code`。
- 单实例：重新部署时先停掉上一版仍在运行的容器；旧记录保留。

目标与部署分开的原因是「域名/端口是项目属性，会跨部署复用」，而部署是事件流；
混成一张表会让端口分配和域名的唯一约束难以表达。

### 2. 部署是异步任务

`POST /deployments` 只做校验、占位（`pending`、`revision`）与 `schedule()`，
立即返回 202；后台协程通过 builder 的 `/containers/run` 启容器，写日志与状态。
前端轮询 `GET /deployments/{id}`。与构建（Day 15）保持一致：**先记录，再执行**，
失败也有一条可查的记录，而不是一个 500。

同一项目用「项目锁 + 数据库 active 检查」保证只有一个 pending/deploying。

### 3. 容器由 builder 启动，参数白名单固定

builder 的 `/containers/run` 只接受：

- 镜像必须是 `aifactory/apps/<slug>:vN`；
- 容器名必须是 `aif-app-<slug>-vN`；
- 宿主机端口必须在 14100–16100；应用容器监听端口为 8080；
- env 键 `^[A-Z][A-Z0-9_]{0,63}$`，值 ≤1024；
- labels 键 `[a-zA-Z0-9._/-]`，值截断到 200。

固定 argv：`docker run -d --restart unless-stopped --network aif-edge -p <port>:8080`，
不经 shell。backend 只发 HTTP + token，无法注入任意 docker 参数。

### 4. 路由：Docker provider 不可用，改由 builder 写 file provider

Traefik 仍监听 80，负责 Host 路由；但不再依赖 Docker provider 发现容器。
builder 在容器启动成功后，向共享卷 `aif-traefik-dynamic` 写：

```yaml
http:
  routers:
    aif-app-<slug>-vN:
      rule: Host(`<app_host>`)
      entryPoints: [web]
      service: aif-app-<slug>-vN
  services:
    aif-app-<slug>-vN:
      loadBalancer:
        servers:
          - url: http://aif-app-<slug>-vN:8080
```

Traefik 用 `--providers.file.directory=/etc/traefik/dynamic --providers.file.watch=true`
热加载。停止容器时把文件改名为 `.yml.off`，启动时恢复；部署失败时删除。
容器与 Traefik 同在 `aif-edge`，服务名就是容器名，Docker DNS 直接可解析。

Docker provider 的 label 仍然打在容器上（便于人工排查和未来切回），但不再作为路由来源。

## 被否方案

| 方案 | 否决原因 |
|---|---|
| 给 backend 挂 `docker.sock` 直接 `docker run` | 违背 ADR-031；backend 一旦被 RCE 等于宿主 root |
| 用 Docker Compose 为每个应用生成 project | 需要把 compose 文件写进工作区并管理 project 生命周期，Day 16 过重；单实例用 `docker run` 够 |
| 端口映射交给 Traefik（只做 Host 路由，应用直接监听随机端口） | 仍要 docker provider/文件发现端口，且本机 provider 已坏 |
| 升级 Traefik 到 3.2+ | 镜像仓库镜像不可用，`docker pull` 失败；不能把交付依赖在网络可达性上 |
| 现在就做 TLS（443 + 证书） | 按 ADR-026，证书由反向代理/内网 CA 终结；Day 16 只做 HTTP，443 留给部署文档与 Day 27 |

## 后果

- 正面：部署链路完全可测（`check-day16.ps1` 真启容器、真访问、真停启）；backend 仍无 Docker 权限；
  域名/端口/版本/日志都可审计；为 Day 18 回滚留下 `revision + image_ref`。
- 负面：file provider 的 YAML 由 builder 生成，格式错误会让整份动态配置失效——因此容器名与
  host 都在写入前用正则校验；同一时刻只支持一个 Traefik 实例（单机假设）。
- 已知债务：容器日志没有采集（Day 27 日志/监控）；没有健康检查探针，部署成功只代表容器
  `docker run` 成功 + 端口可访问（验收脚本会真实 HTTP GET）。
