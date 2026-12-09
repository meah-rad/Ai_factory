# 托管运行平台路线 / Hosted runtime roadmap

## 产品目标 / Product goal

让开发者在 WorkBuddy、DeepSeek、豆包等本地 Agent 完成开发后，通过一个 Skill 将轻量 Web 工具发布到平台。平台负责构建、发布、运行、日志、更新和回滚；平台管理员负责查看实例和宿主机资源。

After a local Agent finishes a lightweight web tool, one Skill should publish it to the platform. The platform builds, runs, updates, logs, and rolls back the service; an operator can inspect instances and host resources.

首批负载包括 Office 文档处理、数据转换和内部效率工具。目标容量为 100+ 个轻量实例，但最终容量必须由宿主机规格、资源限制和并发验收确定。

## 当前已实现 / Implemented on codex/61sol

- 单机 Docker Compose 平台：Backend、Frontend、Builder、Sandbox、PostgreSQL、Redis、Traefik。
- 异步工作流：需求、PRD、任务、Agent 开发、测试、镜像构建、部署和访问验证。
- `skills/aifactory-deploy`：本地 Agent 将项目目录同步到预先创建的 AI Factory 项目，构建镜像并部署，最后返回 URL。
- 每个项目从 `14100–16100` 分配一个稳定宿主机端口；应用容器默认监听 `8080`，Docker 发布为 `<host_port>:8080`。
- 应用容器具备 CPU、内存、PID 上限和基础安全限制；支持停止、启动、重启、日志、资源采样、回滚和使用分析。
- 已有平台项目保留 Traefik Host 路由作为兼容入口；局域网使用部署返回的 `http://<DEPLOY_PUBLIC_HOST>:<host_port>`。

## 当前限制 / Current limitations

- 发布 Skill 需要先在平台创建团队、项目，并配置 `AIFACTORY_URL`、`AIFACTORY_TEAM_ID`、`AIFACTORY_PROJECT_ID`、`AIFACTORY_TOKEN`。
- 发布入口按 UTF-8 文本同步；会跳过 `.env`、依赖目录、构建目录和二进制文件。`.zip/.7z` 项目需要先解压到目录。
- 所有应用目前共享 `aif-edge` 网络，实例间网络隔离仍需加强；不应把当前版本直接作为不可信多租户公网托管平台。
- 已有团队级 owner/admin 权限；独立平台级超管、跨团队实例总览和宿主机统一控制台尚未完成。
- 端口分配解决了访问入口问题，不等于单机已经通过 100+ 实例容量验收。

## 下一步 / Next steps

### 1. 发布链路 / Publishing

- 支持安全的 ZIP/7z 归档上传、增量同步和排除规则。
- 支持首次发布自动创建项目和可撤销的部署令牌。
- 对大文件、二进制资源和上传目录提供明确的 manifest 与大小限制。

### 2. 隔离与准入 / Isolation and admission

- 按项目创建独立 Docker 网络，Traefik 只连接对应应用网络。
- 应用不能访问 Backend、Builder、数据库、Redis 或其他应用。
- 根据 CPU、内存、磁盘和端口池余量拒绝不适合的新部署。

### 3. 平台运维 / Platform operations

- 增加平台级超管角色和审计。
- 跨团队查看实例、容器状态、端口、镜像、运行时长和资源占用。
- 查看宿主机 CPU、内存、磁盘、Docker 镜像与卷占用，并执行受审计的停止、启动、重启和回收。

### 4. 可靠性 / Reliability

- HTTPS、自定义域名、证书续期和访问控制。
- 部署探活、自动回滚、日志留存、备份恢复和告警。
- 对 100+ 轻量实例进行并发部署、持续运行、重启恢复和资源争抢验收。

## 当前验收边界 / Acceptance boundary

当前分支已经验证轻量 Web 工具可以构建并通过固定宿主机端口访问。完整的 100+ 实例、多租户网络隔离和平台级超管能力仍属于后续阶段，文档不把它们描述为已完成能力。

This branch has verified that lightweight web tools can be built and reached through stable host ports. 100+ instance capacity, multi-tenant network isolation, and platform-wide operator controls remain future work.
