# ADR-033 运行监控与使用分析：只读现状 + 日志派生指标

- 状态：已采纳（Day 17）
- 日期：2026-12-04
- 关联：ADR-016（应用使用分析）、ADR-031（builder 侧车）、ADR-032（应用部署）

## 背景

Day 16 之后，应用已经能真实上线，但平台还不知道「它现在活着没有、有没有人在用」。
ROADMAP Day 17 要求容器状态、重启、日志、异常与 CPU/内存监控，同时落地 M11
的建表与采集管线。`MODULES.md` 原计划用 Celery beat 跑采集与日汇总，但当前
部署里没有 broker、没有 worker，也没有运维预算维护它们。

## 决策

1. **两套数据分界**：M09 记录「容器现在怎么样」（秒级、短期）；M11 记录
   「产品有没有价值」（日级、长期）。两者都归属团队/项目，不共享表。
2. **backend 不碰 docker.sock**：所有 inspect/stats/logs/restart 都发到 builder 的
   `/containers/*`，沿用 ADR-031 的安全边界；builder 只接受 `aif-app-*` 容器名。
3. **采样与采集用 lifespan 里的 asyncio 周期任务**，不引入 Celery：
   - `runtime_service.sampler_loop()` 每 30 秒采样所有 `deployed` 容器；
   - `analytics_service.ingest_loop()` 每 60 秒增量读 Traefik `access.log`，
     随后汇总当天并清理 30 天前事件。
   两者都有开关（`RUNTIME_SAMPLER_ENABLED` / `ANALYTICS_INGEST_ENABLED`），
   失败只记日志，不影响请求。
4. **原始日志是事实，指标是派生视图**：`m11_visit_events` 存解析后的事件，
   `m11_ingest_cursors` 以 `inode + offset` 记录位点；行解析失败只累加 `skipped`，
   不猜测内容。日汇总与评分卡可以随时重算。
5. **路由映射**：Traefik 的 `RouterName` 形如 `aif-app-demo-v1@file`，统一去掉
   `@provider` 后缀后与 `m08_deployments.container_name` 对齐，从而归属项目与团队。
6. **隐私边界**：只存 `ip_hash = sha256(团队盐 + ip)[:32]`、UA family、
   `session_id = sha256(团队盐 + ip + ua)[:16]`；不存明文 IP、完整 UA、请求体与
   query 参数值。
7. **评分可解释**：`score_for` 由 UV（40）、会话深度（30）、错误率（20）、回访（10）
   构成，`grade` 为 A≥80 / B≥60 / C≥40 / D≥20 / E；评分卡随日汇总一起写。

## 被否方案

| 方案 | 否决原因 |
|---|---|
| Celery + Redis broker + beat | 当前只需要两个幂等周期任务，多两个进程与一套重试/监控；asyncio 任务后续可平移到 Celery |
| backend 直接读 docker.sock | 破坏「唯一 socket 持有者」的安全边界（ADR-031） |
| 在应用内埋点 | 要求每个生成的应用配合，历史应用无法覆盖；网关日志零侵入 |
| 只存日聚合、不存原始事件 | 无法重算、无法排障，口径一变就要重放日志 |
| 用 Cookie 做精确 UV | 涉及生成应用的会话逻辑，当前先用 IP 哈希近似，`aif_sid` 留到模板阶段 |

## 后果

- 正面：运行与使用数据全部来自平台已有组件（builder + Traefik），没有新增服务；
  原始事件可重放，评分可解释，隐私风险低。
- 负面：采样精度受 30 秒间隔限制；UV 是 IP 近似值（NAT 后偏低）；日汇总在
  跨天边界可能有几秒延迟；进程内任务在多副本部署时需要改为分布式锁。
- 迁移路径：引入 Celery 时，把 `sampler_loop` / `ingest_loop` 的函数体原样搬进
  任务即可，数据表与接口不变。

## 验收

`scripts/check-day17.ps1` 真实部署一个 Python 服务，经 Traefik 访问 5 次（含 1 个
500）：运行总览返回 `running`、采样 `cpu=0.02% / mem=13.11MB`、容器日志可读、
重启后仍可访问；增量采集 `pv=6, uv=1, errors_5xx=1, p95=2ms`；非法 range 422、
成员采集 403、跨团队 404。
