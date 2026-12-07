# ADR-034 部署回滚、容器资源上限与旧版本清理

- 状态：已采纳（Day 18）
- 日期：2026-12-05
- 相关：ADR-032（应用部署）、ADR-033（运行与使用分析）、`builder/server.py`、
  `backend/app/modules/m08_release/`、`docker-compose.yml`

## 背景

Day 16 把「项目 → 镜像 → 容器 → URL」打通，但每次上线只是用新镜像覆盖旧容器：
历史记录虽然保留，却没有真正的回滚入口；应用容器没有内存/CPU/进程数上限，一个死循环
或内存泄漏就能拖垮整台 Docker VM；旧容器和 Traefik 路由只增不减；模型网关
`glm-5.3-flash` 的长输出不稳定，需要评估替代模型。

本轮要回答四个问题：

1. 回滚是「把旧记录改回 deployed」还是「用旧镜像重新部署一次」？
2. 资源上限放在哪里，才能保证所有应用都受约束、又不能被部署请求绕过？
3. 部署成功后旧容器/路由什么时候删，失败时怎么保证旧版本还在？
4. 每日对账删除什么、保留什么，怎样避免删掉还能回滚的镜像？

## 决策

### 1. 回滚 = 用旧镜像新建一条部署记录

`POST /deployments/{deployment_id}/rollback`：

- 权限 `project:write`，跨团队一律 404（`DEPLOYMENT_NOT_FOUND`）。
- 允许回滚到本项目 `deployed` / `stopped` / `failed` 的历史版本；`failed` 仅当目标镜像
  仍在本机（builder `GET /images/inspect`），否则 422 `DEPLOY_IMAGE_MISSING`。
- 拒绝回滚到「当前正在运行的版本」自身（422 `VALIDATION_FAILED`）。
- 复用现有 `m08_deploy_targets`（同一个域名与端口），`revision = 当前最大 + 1`，
  新记录 `rolled_back_from` 指向来源版本；迁移 `0017` 增加可空自引用外键
  `ON DELETE SET NULL`。
- 走与普通部署完全相同的「停旧容器 → 起新容器 → 写 Traefik 路由」链路，
  不新增 `rolled_back` 状态，也不修改历史记录。

不把旧记录直接改回 `deployed`，是因为运行事实（镜像、容器、时间、谁触发）必须各留一条；
否则历史会被覆盖，审计与「哪次部署在跑」都说不清。

### 2. 资源上限由 builder 统一注入

builder 的 `docker run` 固定追加：

```
--memory=<DEPLOY_MEMORY_LIMIT>      默认 23296m（Docker VM 26.76 GiB 的 ~85%）
--memory-swap=<DEPLOY_MEMORY_SWAP>  默认与 memory 相同（禁用额外 swap）
--cpus=<DEPLOY_CPU_LIMIT>           默认 10（VM 12 vCPU 的 ~85%）
--pids-limit=<DEPLOY_PIDS_LIMIT>    默认 512
```

这些参数由 builder 自己拼进 argv，backend 只传镜像/名称/端口/env/labels，无法覆盖或省略；
非法值在 builder 启动时校验，直接 503。平台容器另在 `docker-compose.yml` 用
`deploy.resources.limits` 限制（builder 2 CPU / 4 GiB），避免构建任务抢占应用资源。

sandbox 保留原有的 `mem_limit=1g`、`pids_limit=256`，**不上调**为 4 CPU / 8 GiB：
沙箱执行的是不可信代码，现有值更严格，上调会削弱隔离。

### 3. 成功删旧、失败恢复旧

- 部署成功后：停掉并 `docker rm -f` 上一版仍在运行的容器，删除其 `.yml` / `.yml.off`
  路由文件（`DEPLOY_CLEANUP_OLD_ENABLED=true`）。旧部署记录保留，镜像保留。
- 新版本启动失败：先删除本次半成品容器（释放端口），再尝试 `start` 旧容器并把旧记录
  改回 `deployed`；恢复失败只告警，不掩盖原始部署错误。
- builder 停/启容器失败且不是「容器不存在」时返回明确错误；backend 不再把
  `start` 失败当成成功（避免「状态 deployed 但容器已没了」）。
- 镜像**不自动 prune**：历史版本仍可能被回滚引用；磁盘超过 `DISK_ALERT_PERCENT`（默认 80%）
  只记录 `deploy_disk_high` 告警，由人工按「>30 天且无部署引用」清理。

### 4. 每日孤儿巡检

backend lifespan 启动 `deploy-patrol` 协程（`DEPLOY_PATROL_ENABLED`、默认 86400 秒、
启动后延迟 300 秒）：读取所有 `deployed` / `pending` / `deploying` 记录的容器名作为 keep 清单，
调用 builder `POST /maintenance/orphans`：

- 删除不在 keep 清单里的 `aif-app-*` 容器；
- 删除没有对应容器的 `.yml` / `.yml.off` 路由；
- 支持 `dry_run`，默认 `apply=true` 只在周期任务里使用。

巡检不碰镜像、不碰其他前缀容器，避免误删构建缓存或用户自己的容器。

### 5. 模型切换先探测后切换

`docs/DECISIONS-2026-12-04.md` 原决定取消 `glm-5.3-flash`、改用 `Qwen3.8-27B-AWQ`。
Day 18 实测两个已配置凭据都无法调用 Qwen：

- Loctek `https://itsub1.loctek.com/lite/v1`：`/models` 只有 `glm-5.3-flash`；
  调用 Qwen 返回 403 `key_model_access_denied`。
- A6API `https://a6api.vip/v1`：`/models` 只有 `gpt-6-sol`；
  调用 Qwen 返回 403 `model_not_allowed`。

2026-12-07 门户授权 `deepseek-flash`，同日完成切换：

- 默认模型改为 `deepseek-flash`，`glm-5.3-flash` 保留为 `Loctek-GLM` 回退条目。
- 自检脚本选型由 `glm*` 改为 `deepseek*`；预算按实测回写为 planner 2000 / architect 4000 /
  coder 6000 / tester 3000。
- `check-agents`（971 tokens / 5.0s）、`check-graph`（9237 tokens）、`check-day12`
  （45007 tokens、`test_exit=0`）、`check-skills`、`check-tools` 均通过。
- Qwen 仍未出现在 `/models`，本次不采用；`deepseek-flash` 也是推理模型，长输出仍有
  `max_tokens` 截断风险，需保留 422 `AGENT_OUTPUT_INVALID` 的诊断提示。

## 后果

- 回滚可审计、可重复；旧镜像保留使历史版本可回滚，代价是磁盘增长，需要人工水位告警。
- 单容器最多使用 VM 的 ~85%，多个应用同时打满仍可能互相影响；后续若需要硬隔离，
  应上 cgroup 配额或独立节点，而不是继续调大单容器上限。
- 巡检只按数据库 keep 清单对账；数据库丢失/回滚时可能误删容器，因此先 `dry_run`
  验证再开启 `apply`。
- 模型已切到 `deepseek-flash`（Qwen 不可用）；它仍是推理模型，长输出截断风险未完全消除，
  Day 19 端到端前需继续观察 `finish_reason=length` 与 422 诊断。
