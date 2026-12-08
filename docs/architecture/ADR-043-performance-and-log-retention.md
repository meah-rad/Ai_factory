# ADR-043：性能压测、日志容量与访问数据保留

- 状态：已采纳（Day 28）
- 日期：2026-12-08
- 相关：ADR-016（访问分析）、ADR-023（运行采样）、ADR-037（成本与可观测性）

## 背景

Day 28 要回答三个问题：小规模并发下 API 与应用是否稳定、Traefik 访问日志会不会无限增长、
`m11_visit_events` 长期保留是否会拖慢查询。验收要求压测规模小、尽量复用已有镜像，不额外拉起大量容器。

## 决策

### 1. 压测用 Python 标准库，复用已有应用镜像

`scripts/bench_day28.py` 只依赖 `urllib`/`threading`，在 backend 容器内运行：

- `api` 模式：登录后并发请求 `/auth/me`、`/projects`、`/teams`、`/analytics/overview`，默认 120 请求 / 6 并发；
- `hosts` 模式：经 `http://traefik/` 带 `Host` 头访问已部署应用，默认 24 请求 / 4 并发；
- 输出 JSON：requests/errors/rps/p50/p95/p99/statuses。

验收脚本只部署 **两个** 应用容器，并且通过 `docker tag` 给已有镜像加一个本项目唯一 tag，
再用一条 `m08_images` 成功构建记录复用该镜像层，不重新构建、不新增镜像层。

### 2. Traefik 日志用 copy-truncate，指标暴露容量与解析质量

Traefik 以文件方式写 access.log，Compose 中不接管其轮转。`scripts/rotate-traefik-log.ps1`
在容器内执行 `cp access.log access.log.<UTC>.gz` 后 `: > access.log`，默认保留 3 份；
轮转后断言活动文件为 0 字节。

`/metrics` 增加：

- `aif_traefik_access_log_bytes`、`aif_traefik_access_log_present`、`aif_traefik_access_log_alert`；
- `aif_traefik_parsed_lines`、`aif_traefik_malformed_lines`、`aif_traefik_unmatched_lines`。

阈值 `TRAEFIK_LOG_ALERT_BYTES` 默认 50MB；解析失败累计非 0 时记录 `traefik_access_parse_errors` 警告。

### 3. 访问数据不引入声明式分区，先用索引 + 保留期清理

`m11_visit_events` 已有 `(project_id, ts)`、`(team_id, ts)`、`(ts)` 索引，足够支撑
30 天窗口的按项目/团队聚合。声明式分区需要重建表与迁移历史数据，收益在本规模下不足以抵消风险，
本轮不采用。

改为：`POST /analytics/retention {days}`（默认 30，owner/admin）按 `ts < now - days` 删除，
返回删除行数与 cutoff；`analytics_repo.purge_before` 用单条 `DELETE`，依赖 `ts` 索引。

### 4. 项目列表补 `(team_id, created_at)` 复合索引

项目列表按团队 + 创建时间倒序分页，补 `ix_m02_projects_team_created`，迁移 0025。

## 后果

- 压测可在 2 个应用容器、0 个新镜像层的前提下重复执行；结果只作容量参考，不是 SLA 承诺。
- 日志容量与解析质量可被 Prometheus 采集；轮转目前由运维脚本触发，未做常驻 sidecar。
- 30 天清理是显式接口，未自动定时；需要更严格保留策略时再挂定时任务。
- 分区留到数据量真正需要时再做，避免现在承担迁移风险。
