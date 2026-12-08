# ARCHITECTURE — AI Software Factory V1.0

> 状态：**已冻结（Day 1）**。后续变更必须走「架构变更记录」流程，见文末 §11。
> 本文档是唯一的架构事实来源；`MODULES.md`（模块边界）、`API_CONVENTIONS.md`（接口规范）、
> `docs/database/`（表结构）都是本文的下游产物。

---

## 1. 目标与约束

### 1.1 系统要解决的问题

把「一句话需求」变成「可访问的、跑在 Docker 里的小软件」，并且这个过程中的人只做三件事：
提需求、定规则、验收结果。

完整链路（V1.0 必须端到端打通）：

```
需求 → PRD → 任务 DAG → Agent 开发 → 测试 → 修复 → 构建镜像 → 部署 → 运行/日志 → 迭代
```

### 1.2 现实约束（这些约束决定了下面所有选型）

| 约束 | 数值 / 事实 | 对架构的影响 |
|---|---|---|
| 工期 | 30 天，单人 + AI 编码 | 只能做模块化单体，禁止微服务 |
| 每日投入 | 6–8 小时 | 单个模块必须能在 1–2 天内交付并验收 |
| 目标用户 | 小团队（≤ 20 人 / ≤ 10 项目并发） | 不需要分库分表、不需要多集群 |
| 部署形态 | 自建单机 Docker | 不提 Kubernetes，不做多租户 SaaS 隔离 |
| 模型依赖 | 外部 API（OpenAI / Claude / DeepSeek） | 必须有 Provider 抽象与降级路径 |
| 最大风险 | Agent 失控 / 代码冲突 / 容器逃逸 | 强隔离 + 步数预算 + 受控部署服务 |

### 1.3 V1.0 明确不做（非目标）

写下来是为了防止范围膨胀：

- ❌ Kubernetes / 服务网格 / 多节点调度
- ❌ 微服务拆分、独立数据库、消息队列（Kafka/RabbitMQ）
- ❌ 前端 SSR/SSG 级 SEO 优化（管理后台与生成应用都不依赖搜索引擎流量）
- ❌ 多租户 SaaS 计费、对外开放注册
- ❌ Agent 自主决定架构（架构决策必须走人工确认点）

> **范围变更（2026-12-02）**：原「国际化多语言 = 非目标」已撤销，改为 V1.0 必做（中/英/越），
> 见 ADR-015；同时新增 **M11 应用使用分析与运营**，见 ADR-016。两者均已写入本文件与 ROADMAP。

---

## 2. 架构决策记录（ADR 摘要）

| # | 决策点 | 选择 | 理由（为什么不选另一个） |
|---|---|---|---|
| ADR-01 | 服务拆分粒度 | **模块化单体**（1 个后端镜像 + 1 个 worker 镜像） | 30 天内每多一个服务就多一份部署/调试/事务成本；模块边界先用代码约束，等到真的需要再拆 |
| ADR-02 | 后端语言/框架 | **Python 3.12 + FastAPI** | Agent/LLM 生态在 Python 最全；FastAPI 原生 OpenAPI，省掉手写 API 文档 |
| ADR-03 | 前端 | **Next.js 14 App Router + TypeScript + Tailwind + shadcn/ui** | 管理后台是重表单/重表格场景，shadcn 提供可控组件源码而非黑盒依赖 |
| ADR-04 | 主数据库 | **PostgreSQL 16**，单库 + 表名前缀分模块 | 单库保证跨模块事务；表前缀（`m03_*`）给出归属信号，未来可低成本拆库 |
| ADR-05 | Redis 定位 | **只做 3 件事**：Celery broker/result、短期缓存与锁、SSE 日志 pub/sub | Redis 不作为事实来源。任何「丢了就不可恢复」的数据一律落 PG |
| ADR-06 | 异步执行 | **Celery + 独立 worker 进程**（与后端同镜像不同 entrypoint） | 比自研线程池可靠（重试/超时/可见性），比独立消息队列轻 |
| ADR-07 | Agent 协议 | **自研 Adapter 接口 + OpenAI Compatible 客户端** | 供应商 API 差异被收敛到 Provider 层；换模型不改 Agent 代码 |
| ADR-08 | 代码隔离 | **每任务一个 Docker 容器 + 独立 Git worktree/branch** | 防多 Agent 改同一文件；分支最后由受控合并集成 |
| ADR-09 | Docker 权限 | **后端绝不挂载 `docker.sock`**；容器操作只由 `deploy-service` 执行，且走命令白名单 | 这是 V1.0 最大安全红线，见 §7 |
| ADR-10 | 鉴权 | **JWT（access 15min + refresh 7d 轮换），HS256** | 单机单域，无需 JWKS/RSA；后续上多域再换 RS256 |
| ADR-11 | 多租户隔离 | **共享库共享表 + 行级 `team_id`**，由仓储层统一注入 | 团队 ≤ 20 人规模，独立 schema/库是过度设计 |
| ADR-12 | JSON 命名 | **snake_case**（前后端一致） | 免去一层 camelCase 转换，减少前后端字段名不一致的 bug |
| ADR-13 | 反向代理 | **Traefik**（Day 16 引入） | 原生 Docker provider + label 路由，用户应用发布只需打 label |
| ADR-14 | 时区 | **全部存 UTC（`timestamptz`）**，出参 ISO8601 带 `Z`，前端本地化 | 杜绝"差 8 小时"类 bug |
| ADR-15 | 多语言 | **语言注册表（`m01_locales`）+ 字段映射（`*_i18n jsonb`）**，`/zh\|/en\|/vi` 路径前缀；后端只返回错误码 | 加语言 = 插一行 + 一份词典，零代码；见 `docs/architecture/ADR-015-i18n-multilingual.md` |
| ADR-16 | 应用使用分析 | **新增 M11**：Traefik access log 零侵入采集 + 日聚合 + 透明潜力评分 | 见 `docs/architecture/ADR-016-app-usage-analytics.md` |
| ADR-17 | 会话与认证 | **access 15min（HS256，不含 roles）+ refresh 7d 一次性轮换（存 sha256）+ family 复用检测**；RBAC 收口 `core/rbac.py`，团队隔离落仓储层 | 短 access 限暴露窗口；令牌里不带角色避免降级后 15 分钟越权；见 `docs/architecture/ADR-017-auth-session.md` |
| ADR-18 | 项目中心 | **需求是版本栈（只追加）+ 项目软删除（部分唯一索引）+ 显式状态机（归档只读）+ 配置 KV（`null` 删键）** | 需求是历史事实，改写会让「为什么做这个功能」无法追溯；`project_id` 是 M03/M06/M08/M11 的外键，物理删除会留下悬空引用；见 `docs/architecture/ADR-018-project-requirement-stack.md` |
| ADR-19 | 工作区与沙箱 | **工作区路径由 `team.slug/project.slug` 推导（不落库）+ 独立 sandbox sidecar 执行白名单命令（backend 不持 docker.sock、不本地 subprocess）** | 路径可重现、改名不迁移；沙箱不可达时 503 而非降级，否则隔离形同虚设；见 `docs/architecture/ADR-019-workspace-sandbox.md` |
| ADR-20 | 镜像来源 | **优先本地已有镜像 → Docker Hub 官方 → 华为云 SWR** | 本机镜像源（nju）对 HEAD 返回 403，拉取即失败；基线镜像固定为本地已有 tag（如 `python:3.12-slim-bookworm`），避免每次构建都依赖外网 |
| ADR-21 | 模型接入 | **只做 OpenAI 兼容适配器 + AES-256-GCM 加密存 Key（根密钥由 HKDF 从 `SECRET_KEY` 派生）+ 多地址故障转移 + 以上游 `usage` 计量** | 两家供应商同协议，多协议抽象在 V1.0 没有收益；JWT 与字段加密共用原始密钥会让一处泄漏变成两处失守；实测网关域名含一个 TLS 立即 EOF 的坏 IP，默认客户端 100% 失败；见 `docs/architecture/ADR-021-model-provider-access.md` |
| ADR-22 | Agent 定义与版本 | **定义（`m03_agents`）与行为快照（`m03_agent_versions`）分表，行为字段变了才追加版本；运行时锁定版本；四角色模板是只读常量** | 运行记录要能归因到具体 prompt 才可复现；整行复制会让改名也产生版本；不预置模板数据，因为模板必须引用团队自己的供应商与模型；见 `docs/architecture/ADR-022-agent-definition-versioning.md` |
| ADR-23 | 多 Agent 流水线 | **线性四角色链（Day 9 起由 ADR-24 的通用 DAG 取代）、后台 `asyncio` 执行 + 202 + 轮询、步骤存 Agent 快照、每步有限重试、重启只标中断；推理模型的预算不足在 `complete()` 内做一次上限 8192 的升级重试** | 分钟级任务装不进同步 HTTP（Day 7 已被 Next 代理掐断）；快照让历史记录不被后来的 prompt 改动篡改；预算升级收口在一处，避免每个调用方各自处理「只有推理没有正文」；见 `docs/architecture/ADR-023-pipeline-orchestration.md` |
| ADR-24 | 任务编排（DAG） | **一张图 = 节点（node_key）+ 依赖边 + 事件流；四角色流水线只是线性 DAG 模板；暂停靠循环重读状态、取消只在节点边界生效、step_timeout_seconds 与 max_parallelism 按图配置；重启只标中断不续跑** | seq 表达不了「等两个前驱都完成」、单步超时与单节点重试；两套调度会让重试/恢复/权限各写两遍；暂停时取消协程需要重建任务语义，中断在跑的模型调用还会留下半截计费；见 `docs/architecture/ADR-024-task-graph-orchestration.md` |
| ADR-25 | Skill 中心 | **SKILL.md（YAML front-matter + 正文）为唯一真相；整数版本只增、semver/checksum 不重复；不做 i18n/软删，只停用；绑定在 Agent 版本上，执行时把 Skill 正文注入 system prompt 并把快照写入 run；缺失 fail-closed、停用跳过、总预算 16000 字符** | 自由文本无法回答「上次用的是哪一版」；版本不可变让每次 run 可复现；停用代替删除避免绑定悬空；按字符而非 token 计价才能在三处（API/UI/执行前）用同一把尺子；见 `docs/architecture/ADR-025-skill-center.md` |
| ADR-26 | 内网部署与身份演进 | **内网单机 + 反向代理终结 TLS；内网域名 + 自签证书（mkcert 本地 CA），80 只跳转、不启用 HSTS；先保留邮箱自注册，飞书按 `m01_user_identities(provider, external_id)` 映射表增量接入，不改 JWT 与用户主键** | 内网没有公网域名，HTTP 下 `crypto.subtle`/`Secure` Cookie 都不可用；把 open_id 塞进用户表会让「一人多身份」无法表达、换企业即污染；见 `docs/architecture/ADR-026-intranet-deployment-and-identity.md` |
| ADR-27 | Agent 工具调用 | **协议与注册表放 `core/tool_runtime.py`，实现由 M06 注册、`app.main` 装配；工具只在项目工作区执行（路径校验 + 沙箱白名单）；`max_steps` 硬约束工具循环；每次调用写 `m03_agent_tool_calls` 并随 run 返回；可预期失败回给模型自纠，不判整次运行失败** | M03 不能依赖 M06（import-linter 已钉死），但工具必然横跨两者；模型循环是最容易烧钱的故障模式，必须硬失败；只存 `run.output` 无法按 run/团队索引审计；见 `docs/architecture/ADR-027-agent-tool-calling.md` |
| ADR-28 | 开发流水线 | **固定 `planner → architect → coder → tester` 四角色；测试由平台在沙箱里跑 `python -m unittest discover -v`，以退出码判定；失败带输出回 Coder，最多 `max_fix_rounds` 轮；同项目同时只允许一个运行；四阶段各自写 `m03_dev_steps` 并累计 tokens** | 让 Tester Agent 自证「测试通过」不可复核；不改造通用 DAG 是因为回边（失败重试）会破坏其无环模型；并发改同一工作区会产生互相覆盖的幽灵改动；见 `docs/architecture/ADR-028-dev-pipeline.md` |
| ADR-29 | 工作区可视化 | **diff 实时计算不落表；`GET /git/diff` 含未跟踪文件的合成 diff；编辑复用 `PUT /workspace/file`；不做自动保存与语法高亮** | 未提交变更随时变化，缓存只会带来失效问题；`git diff` 对未跟踪文件为空，是最容易误判的点；自动保存会让每次按键都起沙箱进程；见 `docs/architecture/ADR-029-workspace-visualization.md` |
| ADR-30 | 测试中心 | **独立记录测试运行与用例，原始输出可重放；状态由退出码与计数判定而不由模型自评；归因是启发式的，只用于排序；修复仍由开发流水线负责，不建修复表** | 让同一份「当前代码是否通过」的答案可回看、可追踪趋势；解析失败不能阻断运行落库；见 `docs/architecture/ADR-030-test-center.md` |
| ADR-31 | 构建系统 | **独立 `builder` 侧车唯一持有 `docker.sock`，backend 只走带密钥的内网 HTTP；上下文限定 `/workspaces` 项目根，tag 固定 `aifactory/apps/<slug>:v<N>`；工作区自带 Dockerfile 优先，否则按技术栈生成并写回；失败一律落库并收敛状态，不允许停在 building** | backend 不挂 socket 是既定安全边界；写回 Dockerfile 才能让构建可复现、可排障；版本自增避免同一 commit 重复构建互相覆盖；内网镜像源不可靠，基础镜像固定为本机已有 tag；见 `docs/architecture/ADR-031-build-system.md` |
| ADR-32 | 应用部署 | **目标与部署分离：一个项目一个域名/固定端口的目标，每次上线一条 revision 记录；部署异步 202 + 轮询；容器由 builder 用固定 argv 启停；路由由 builder 写 Traefik file provider 动态 YAML（`.yml.off` 表示停止）** | 域名/端口是项目属性而部署是事件流；backend 不碰 socket；Traefik v3.1 的 Docker provider 与 Engine 29（最低 API 1.44）不兼容且镜像拉不到，file provider 是本机可用的最小方案；单实例先保证可交付，多副本留 V1.1；见 `docs/architecture/ADR-032-app-deployment.md` |
| ADR-33 | 运行与使用分析 | **M09 只读容器现状（inspect/stats/logs），M11 从 Traefik access.log 增量采集并按天汇总评分；采集与采样都用 lifespan 里的 asyncio 周期任务，不引入 Celery/worker；IP 只存盐化哈希，UV 为区间 distinct，评分可解释** | 当前没有 broker/worker 的运维预算，asyncio 周期任务已足够且可平移到 Celery；原始日志是事实、指标是派生视图；隐私边界决定只存哈希；见 `docs/architecture/ADR-033-runtime-and-analytics.md` |
| ADR-34 | 部署回滚与资源上限 | **回滚 = 用旧镜像新建一条 `revision=max+1` 的部署并记录 `rolled_back_from`；资源上限由 builder 在 `docker run` 固定注入（VM 的 ~85%）且不可被请求覆盖；成功删旧容器/路由、失败恢复旧版本；每日按 keep 清单巡检孤儿，镜像不自动 prune** | 运行事实必须每次一条记录才能审计；上限放在唯一的 Docker 执行点才不可绕过；失败时旧版本必须还在；镜像可能被历史版本引用，自动 prune 会让回滚失效；见 `docs/architecture/ADR-034-deploy-rollback-and-resource-limits.md` |
| ADR-35 | 端到端生产编排 | **新增 M12 只做编排：八段固定流程、每段独立状态/输入输出/Token；复用 M03/M07/M08，不重写；后台每段重建 Principal；取消在段边界、重试生成新 Run；验证经 Traefik 访问应用** | 编排与执行解耦才能分别演进/审计；长任务不能持有请求对象；半成品容器不能强行中断；见 `docs/architecture/ADR-035-production-pipeline.md` |
| ADR-36 | 团队权限与项目白名单 | **团队角色是上限，项目成员只收窄：有成员行后名单外 404，owner/admin 旁路；`deploy:execute` 从 `project:write` 拆出；分析分 scorecard 与 CSV 两档** | 需要“只让某人看某个项目”且不泄露存在性；部署/模型/导出是高风险动作需独立门槛；旧项目保持向后兼容；见 `docs/architecture/ADR-036-team-permissions-and-project-members.md` |
| ADR-37 | 模型成本快照与 Prometheus 观测 | **价格存 `models` jsonb，调用时把 `cost_usd` 与 Agent 快照写进用量事件；M11 单向读 M04 组装项目成本视图；`/metrics` 手写文本、按模型聚合、`METRICS_ENABLED` 可关** | 历史账单不能因改价重算；M04 不能反向依赖 M03；抓取指标不暴露团队/项目明细；见 `docs/architecture/ADR-037-model-cost-and-observability.md` |
| ADR-38 | 模板中心 | **内置模板是代码常量，团队模板存完整文件快照；模板是零依赖标准库 Python 应用，自带三语、`aif_sid` 与 beacon；实例化/初始化/复制都只写工作区** | 模板必须与构建协议同步演进，不能留数据库漂移；团队改动不被上游覆盖；见 `docs/architecture/ADR-038-template-catalog.md` |
| ADR-40 | 开发可视化、运营看板与项目级 Skill | **DevStep 记录真实起止时间；看板由 M11 按区间实时算分并给 A/B/C/D 建议；项目 Skill 只存绑定/锁版本，解析结果快照进 DevRun；增量开发读取工作区文本上下文** | 开发运行必须可解释；M10 不依赖 M11；历史 Skill 升级不改写旧运行；见 `docs/architecture/ADR-040-develop-visibility-and-ops-dashboard.md` |
| ADR-41 | 审计日志、路径逃逸与容器隔离 | **变更请求由中间件统一留痕，登录显式记录；文件路径拒绝盘符/..；应用容器 cap-drop ALL + no-new-privileges；沙箱无 docker.sock 且 rootfs 只读** | 新增写接口默认被审计；审计失败不阻断业务；见 docs/architecture/ADR-041-security-audit-and-containment.md |
| ADR-42 | 异常恢复与数据库备份 | **启动时把孤儿 graph/dev/production/deploy 标记失败而不重跑；开发重试新建记录；deployed 容器异常由采样器自动 restart（300s 冷却）；M11 支持按天补算；备份用 pg_dump -Fc 并验证归档** | 恢复不产生第二次计费；多 worker 需再加锁；见 `docs/architecture/ADR-042-recovery-and-backup.md` |
| ADR-43 | 性能压测、日志容量与访问数据保留 | **小并发压测纯标准库实现并复用已有镜像；Traefik 日志 copy-truncate 保留 3 份，容量/解析质量进 /metrics；访问数据先用索引 + 显式保留清理，不引入声明式分区** | 压测结果仅作单机参考；轮转无常驻定时器；30 天清理需显式调用；见 `docs/architecture/ADR-043-performance-and-log-retention.md` |
| ADR-39 | 应用市场 | **M10 只存上架元数据与可见性，访问人数/周环比/评分由 M11 提供，前端按 project_id 合并；私有条目 404 不泄露；复制=新建项目+文件快照** | M10 不得反向依赖 M11；条目可见性不等于项目权限；复制后两边独立演进；见 `docs/architecture/ADR-039-app-market.md` |

> ADR-15 与 ADR-16 是 Day 1 结束时由需求方追加的范围，两条都改变了「V1.0 不做」清单，
> 因此以独立 ADR 文件记录背景、选项与代价，而不是直接改结论。

---

## 3. 总体架构

### 3.1 逻辑分层

```
┌──────────────────────────────────────────────────────────────┐
│ Web Frontend (Next.js)                                       │
│   项目中心 / 需求输入 / Agent 过程可视化 / 日志 / 发布          │
└──────────────────────────────────────────────────────────────┘
                       │ REST /api/v1  +  SSE 日志流
┌──────────────────────▼───────────────────────────────────────┐
│ Application Backend (FastAPI, 模块化单体)                      │
│                                                              │
│  api 层   ── 路由 / DTO 校验 / 鉴权依赖注入                     │
│  service 层 ── 业务规则 / 事务边界 / 编排调用                    │
│  repo 层  ── SQLAlchemy 查询 / 租户过滤                         │
│  models 层 ── 本模块拥有的表                                    │
│                                                              │
│  M01 用户组织   M02 项目    M03 Agent   M04 模型   M05 Skill    │
│  M06 工作区     M07 测试    M08 发布    M09 运行   M10 模板市场  │
│  M11 使用分析（只读消费 M02/M08/M09，不被反向依赖）             │
│  M12 生产编排（串联 M03/M07/M08，不替代它们）                    │
└──────────────────────────────────────────────────────────────┘
        │                    │                        │
        │ Celery task        │ SQL                    │ HTTP（受控）
┌───────▼────────┐  ┌────────▼────────┐   ┌───────────▼──────────┐
│ Worker         │  │ PostgreSQL 16   │   │ Deploy Service       │
│ (Agent 执行/    │  │ 业务 + 任务状态  │   │ 唯一持有 docker.sock │
│  测试/构建)     │  └─────────────────┘   │ 白名单 + 审计         │
└───────┬────────┘  ┌─────────────────┐   └───────────┬──────────┘
        │           │ Redis 7         │               │
        │           │ broker/cache/   │               │ docker API
        │           │ pubsub          │               │
        │           └─────────────────┘               │
        │                                             │
┌───────▼─────────────────────────────────────────────▼──────────┐
│ 隔离沙箱容器（开发）        用户应用容器（运行）                   │
│ 无网络外联(白名单)           Traefik 按 label 路由               │
│ CPU/内存/时间限额            独立 compose project                │
└────────────────────────────────────────────────────────────────┘
        │
┌───────▼────────┐    ┌──────────────────┐
│ Model Router   │───▶│ OpenAI/Claude/   │
│ 成本与降级      │    │ DeepSeek ...     │
└────────────────┘    └──────────────────┘
```

### 3.2 运行时（单机 Docker Compose）

| 服务 | 作用 | 内部端口 | 对外 |
|---|---|---|---|
| `frontend` | Next.js | 3000 | 经 Traefik / 直接宿主端口 |
| `backend` | FastAPI（uvicorn） | 8000 | 仅内网 + `/api` 前缀 |
| `worker` | Celery worker（+beat） | — | 不对外 |
| `deploy-service` | 受控 Docker 操作服务 | 8100 | 仅内网 |
| `postgres` | 业务库 | 5432 | 不对外 |
| `redis` | broker/cache/pubsub | 6379 | 不对外 |
| `traefik` | 入站路由（Day 16+） | 80/443 | 对外 |

**网络分区**：`edge`（traefik ↔ frontend/backend）、`internal`（backend ↔ pg/redis/deploy）。
数据库只挂在 `internal` 上，从 `edge` 不可达。

**M11 的数据入口**：`traefik` 的 access log（JSON）写到绑定卷 `deploy/traefik/logs/access.log`，
`worker` 以只读方式挂同一目录、按 `inode + offset` 增量消费（ADR-016）。
这条链路**不经过被统计的应用**，因此对 AI 生成的应用零侵入。

---

## 4. 后端分层与模块边界（最重要的一节）

### 4.1 包结构

```
backend/app/
├── main.py                 # 应用装配：中间件、路由注册、启动自检
├── core/                   # 跨模块基础设施（任何模块可依赖，core 不依赖任何模块）
│   ├── config.py           # pydantic-settings，启动即校验
│   ├── db.py               # 引擎 / Session / 事务上下文
│   ├── redis.py            # 客户端 + 分布式锁
│   ├── security.py         # JWT 签发校验、密码哈希、权限判定
│   ├── errors.py           # 统一异常与错误码基类
│   ├── logging.py          # 结构化日志 + request_id 注入
│   └── contracts.py        # 跨模块 Protocol / 领域事件定义
├── modules/
│   └── m03_agents/
│       ├── api/            # FastAPI Router（只做协议转换，不写业务规则）
│       ├── service/        # 业务规则 + 事务边界（跨模块唯一可调用入口）
│       ├── repo/           # 数据访问（对外不可见）
│       ├── models/         # ORM 表定义（对外不可见）
│       └── schemas/        # Pydantic DTO
└── platform/               # 跨模块能力（编排器、模型路由、Skill 运行时）
```

### 4.2 依赖规则（CI 检查，违反即失败）

1. **单向**：`api → service → repo → models`。反向导入一律禁止。
2. **跨模块**：只允许三种方式
   - 调用对方 `service` 的公开函数；
   - 依赖 `core/contracts.py` 里定义的 `Protocol`；
   - 订阅/发布领域事件（Celery 任务名常量定义在 `core/contracts.py`）。
   **禁止**跨模块 import 对方 `repo` / `models` / `api`。
3. **core 是叶子**：`core/*` 不允许 import `modules/*` 或 `platform/*`。
4. **platform 可向下**：`platform/*` 可依赖各模块 `service`；模块不得 import `platform`
   （需要反向调用时，接口定义在 `core/contracts.py`，由 `main.py` 装配时注入）。
5. **api 层铁律**：只允许做「取参数 → 调 service → 转 DTO 返回」。出现 `if` 业务判断就是错。

> 落地方式：Day 2 引入 `import-linter` 在 CI 里跑 `lint-imports`，把上面 5 条写成契约。

### 4.3 事务边界

- 事务边界**只在 service 层**开启（`async with uow: ...`），api 层和 repo 层不开事务。
- 一个 service 方法 = 一个事务。跨模块的强一致操作由**调用方 service** 开事务并向被调 service
  传 `uow` 复用（被调 service 检测到已有 uow 则加入，不自开）。
- 需要在事务里调外部系统（LLM、Docker）时，采用 **outbox 风格**：写库 + 发 Celery 任务放在
  同一事务的 `after_commit` 钩子上，不阻塞事务。

### 4.4 模块间通信

| 方式 | 场景 | 例子 |
|---|---|---|
| 同步 service 调用 | 需要立即拿到结果 / 强一致 | M03 创建任务时校验 M02 项目是否存在 |
| Celery 任务 | 长耗时、可重试 | 「跑一次 Agent」「构建镜像」「执行测试」 |
| Redis pub/sub | 单向通知、实时推送 | Agent 步骤日志推给 SSE 连接 |

**禁止**：模块间共享数据库表（读别人的表 = 隐式耦合），需要跨模块读数据只能调对方 service。

---

## 5. 数据架构

### 5.1 约定

- **主键**：业务表 `id uuid`（应用侧 `uuid4()` 生成，避免暴露自增规模、便于预生成）。
- **追加型日志表**（`m03_agent_run_steps`、`m09_log_entries`）：`id bigserial`，便于顺序与分页。
- **表名前缀** = 所属模块（`m01_` … `m12_`）。表清单见 `MODULES.md`。
- **必备列**：`created_at timestamptz not null default now()`、`updated_at timestamptz`。
  租户内资源额外带 `team_id uuid not null` 并建索引。
- **软删除**：仅 `m02_projects`、`m05_skills`、`m08_deployments` 用 `deleted_at`；其余硬删。
- **迁移**：Alembic，`backend/alembic/versions/`，命名 `NNNN_<verb>_<object>.py`。
  迁移只前进不修改历史（已合并的迁移文件禁止改）。
- **枚举**：DB 里用 `varchar` + `CHECK` 约束，不用 PG 原生 enum（改值麻烦）。
- **可翻译文本**：面向用户的文案存 `*_i18n jsonb`（`{"zh-CN":"…","en":"…"}`），
  **禁止 `name_en` / `name_vi` 这类每语言一列**；解析与回退链只在 M01 实现一处（ADR-015）。
  标识符（`slug`、代码、密钥）不翻译，保持 `text`。
- **语言**：支持哪些语言由 `m01_locales` 表决定，代码里不写死语言清单；默认语言存设置表，不写常量。

### 5.2 状态机（持久化在 `m03_tasks.status`）

```
pending → queued → running → (succeeded | failed | cancelled)
                     │
                     ├── running → paused → running         (人工暂停/恢复)
                     └── failed  → retrying → running        (有限重试)
```

规则：**状态只能沿上图箭头迁移**，非法迁移由 service 层抛 `TASK_INVALID_TRANSITION`。
所有状态变更写一条 `m03_task_events`（审计），不允许 UPDATE 覆盖历史。

### 5.3 备份

Day 27 落地：`pg_dump` 每日全量 + WAL 归档可选。备份脚本放 `deploy/backup/`。

---

## 6. 异步与调度

- **任务分类**：`agent.*`（LLM 调用）、`build.*`（镜像构建）、`test.*`、`deploy.*`。
- **队列划分**：`q_agent`（并发 4）、`q_build`（并发 1，构建吃 CPU）、`q_default`。
- **预算护栏**（硬性，写在 worker 入口）：
  - 单次 Agent 运行：`max_steps=30`、`max_tokens=200k`、`timeout=900s`
  - 单任务重试：≤ 3 次，指数退避 30s/2m/5m
  - 超预算 → 状态 `failed`，错误码 `AGENT_BUDGET_EXCEEDED`，保留现场供人工介入
- **持久化**：任何在途状态都落 PG（`m03_agent_runs`），worker 重启后由 `recover_orphans`
  把 `running` 且心跳超时的运行标记为 `failed` 并允许重排。

---

## 7. 安全边界（Day 26 加固，Day 1 先定死规则）

### 7.1 铁律

1. **backend / worker 永不挂载 `/var/run/docker.sock`。**
   需要容器操作一律 `POST http://deploy-service/...`。
2. **deploy-service 只接受白名单操作**：`create_app_container` / `stop` / `start` / `remove` /
   `build_image`。参数经 schema 校验（镜像名正则、端口范围、资源限额），拒绝任意 `docker run`。
3. **沙箱容器默认无外联**，仅允许白名单域名（模型 API、包管理器），由 `--network` + 代理实现。
4. **仓库路径必须落盘在 `WORKSPACE_ROOT` 之下**，路径做 `resolve()` 后前缀校验，防目录穿越。
5. **命令执行走白名单**（`git`, `npm`, `pnpm`, `pytest`, `docker build` 等），禁止 `rm -rf /`、
   `curl | sh`、挂载宿主目录。
6. **API Key 加密存储**：AES-GCM + `SECRET_KEY` 派生密钥，DB 只存密文，出参永远脱敏为 `sk-****abcd`。
7. **审计**：登录、权限拒绝、密钥读取、部署操作、容器删除必须写审计日志。
8. **访问统计不留明文身份**：M11 只存 `sha256(团队盐 + IP)` 前 16 位、UA 只存 family 分类，
   不存请求体、不存 query 参数值、导出不含 `ip_hash`（ADR-016）。

### 7.2 信任边界

```
可信：backend / worker / deploy-service（同一运维主体）
半可信：用户提交的代码、Agent 生成的代码  ← 只能在沙箱容器里跑
不可信：LLM 返回内容（可能诱导执行命令）   ← 视为数据，不视为指令
```

---

## 8. 部署与网络

- **平台自身**：根 `docker-compose.yml`，`.env` 驱动，一条命令 `docker compose up -d`。
- **用户应用**：由 deploy-service 生成独立 compose project（`app_<projectId>`），
  打 Traefik label 得到 `<slug>.<BASE_DOMAIN>` 路由。
- **端口分配**：平台固定；用户应用由 deploy-service 从 `APP_PORT_RANGE` 动态分配并登记。
- **数据卷**：`pgdata`、`redisdata`、`workspaces`（项目代码，宿主目录绑定，便于人工排查）。
- **健康检查**：每个服务必须有 `healthcheck`；`depends_on: condition: service_healthy`。

---

## 9. 可观测性

| 维度 | 方案 |
|---|---|
| 结构化日志 | JSON 行，字段 `ts/level/logger/request_id/team_id/task_id/msg` |
| 追踪 | `X-Request-Id` 贯穿「HTTP → Celery → 沙箱命令」，写入每条日志 |
| Agent 过程 | 每次运行落 `m03_agent_run_steps`（role/tool/输入摘要/token/耗时） |
| 指标 | `/metrics`（Day 21 加 Prometheus 格式）：任务数、失败率、token 消耗、容器 CPU/内存 |
| 应用使用统计 | Traefik access log → `m11_visit_events` → 日聚合 → 潜力评分（ADR-016） |
| 前端可视化 | SSE `/api/v1/tasks/{id}/events` 推日志与步骤状态 |
| 运营看板 | Day 24：团队全部应用的访问量、资源消耗、评分与判定建议 |

---

## 10. 演进预留（对应计划第八节）

| 版本 | 需要在 V1.0 预留的接口 | 预留方式 |
|---|---|---|
| V1.1 多 Agent 深度协作 | Agent 接口里的 `tools` / `handoff` | Adapter 已抽象，加 tool 不改协议 |
| V1.1 增加语言（日/泰…） | 语言清单（`m01_locales`）+ 消息目录 | 后台插一行 → `scripts/sync-locales.ps1` 生成 `frontend/config/locales.json` → 补一份 `messages/<locale>.json`，零代码（ADR-015） |
| V1.2 Skill 资产库 | Skill 文件规范 + 版本表 | `m05_skill_versions` 已按不可变版本设计 |
| V2.0 多环境 | 部署配置的 `environment` 字段 | `m08_deployments.environment` 先固定 `prod` |
| V3.0 自主运营 | 使用量/评分/成本作为决策输入 | M11 的日聚合与 scorecard 已按「可解释」设计（ADR-016），评分只建议不执行 |

**不预留**（明确拒绝过早抽象）：插件系统、通用工作流 DSL、自定义 Agent 脚本语言。

---

## 11. 架构变更流程

1. 在 `docs/architecture/ADR-NNN-<title>.md` 写：背景 / 选项 / 决策 / 后果。
2. 更新本文 §2 表格与对应章节。
3. 涉及数据库的，同时提交 Alembic 迁移。
4. 一次提交只做一件事；提交信息 `arch: ADR-NNN <摘要>`。

> 没有 ADR 的架构改动 = 未批准的改动。这条对 AI 自己同样生效。
