# ADR-045 局域网应用宿主机端口发布

- 状态：已采纳
- 日期：2026-12-09
- 相关：ADR-032（应用部署）、ADR-034（资源上限）、ADR-044（已取代）

## 决策

- 每个项目部署目标持有唯一、稳定的宿主机端口；默认从 14100 到 16100 递增分配。重部署、启动和回滚复用同一个端口。
- `DeployTarget.host_port` 存宿主机端口；既有 `DeployTarget.port` / `Deployment.port` 继续表示容器内 HTTP 端口（默认 8080）。
- Builder 只接受配置范围内的宿主机端口，并通过 Docker `-p <host_port>:<container_port>` 发布。容器保持 CPU、内存、PID 限制。
- `DEPLOY_PUBLIC_HOST` 配置为宿主机可被局域网访问的 IP 或 DNS 名称；部署 URL 使用 `http://<DEPLOY_PUBLIC_HOST>:<host_port>`。
- Docker 发布端口还需要宿主机防火墙允许局域网入站。

## 迁移

已有部署目标按创建时间分配 14100 起的端口。数据库唯一约束防止重复分配，事务 advisory lock 串行化并发首次分配。范围可由 `DEPLOY_PORT_START` / `DEPLOY_PORT_END` 配置。