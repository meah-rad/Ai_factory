# ADR-016 — 应用使用分析与「潜力评估」：新增 M11 模块

- 状态：**已接受**（2026-12-02，Day 1 需求变更）
- 决策人：产品方（用户）提出，架构落地
- 影响模块：新增 **M11**；依赖 M02（项目）、M08（部署）、M09（容器采样）

---

## 1. 背景

现需求：**每个已发布的服务都要有使用统计，后台能看到「多少人访问、消耗多少资源」，
据此判断这个项目是否值得继续投入**（下称「潜力评估」）。

原计划的 M09「运行管理中心」只回答**运行态**问题：容器是不是活着、日志有没有报错、CPU 现在多少。
它不回答**产品态**问题：这个应用一周有多少人用、用得多深、资源花得值不值、要不要下线。

两者生命周期也不同：运行指标是秒级采样、保留几天；使用统计是日级聚合、要长期留着做趋势对比。
把后者塞进 M09 会让「重启容器」和「给应用打分」两个完全不同的关注点共享一张表与一套权限。

## 2. 选项

### 2.1 数据从哪来（最关键的一步）

| 方案 | 覆盖度 | 侵入性 | 可信度 | 结论 |
|---|---|---|---|---|
| **Traefik access log 解析**（平台侧） | 100%（所有经网关的应用） | 零：不碰应用代码 | 高：日志在信任边界内 | ✅ 主通道 |
| 应用内嵌自研埋点 SDK | 只有植入的应用 | 需改应用代码，AI 生成的应用不可强制 | 低：应用本身不可信 | ✅ 仅作精度增强（beacon，可选） |
| 让 Agent 生成的代码自己写统计 | 不可控 | 高 | 极低：LLM 生成的统计代码会错/会泄漏 | ❌ |
| Prometheus + Grafana 做业务统计 | 需要应用暴露业务指标 | 高 | — | ❌（资源指标仍用 Prometheus，见 §2.3） |
| 只统计容器资源 | 有资源、无人数 | 零 | 中 | ❌（缺「多少人」这个核心问题） |

**为什么以网关日志为主**：AI 生成的应用是「半可信代码」，不能假设它会正确埋点、也不能为了统计去改它；
而所有流量都必须经过 Traefik，日志天然完整、格式统一、且在平台自己的信任边界内。
这同时满足了架构的一条隐含原则：**观测能力不应依赖被观测对象的配合**。

### 2.2 UV（多少人）怎么算

| 方案 | 精度 | 代价 |
|---|---|---|
| `ip_hash + ua_family` 30 分钟窗口 | 近似（NAT 后多用户合并，移动网络切换 IP 会拆分） | 零 |
| 应用内 cookie `aif_sid`（beacon 注入） | 精确 | 需模板配合，仅覆盖 Day 22 之后的模板应用 |
| 存明文 IP 做精确去重 | 精确 | **违反隐私底线**，不做 |

**决策**：两列并存 —— `uv_approx`（必有）与 `uv_exact`（有 beacon 时才有值）。
UI 必须标注「近似」字样，不允许把近似值当精确值展示。这是数据诚实性要求，不是技术细节。

### 2.3 资源消耗从哪来

复用 M09 的容器采样（数据来自 `deploy-service`，后端不接触 `docker.sock`，见 ADR-009），
由 M11 按天聚合成 `cpu_seconds`、`mem_mb_hours`、`net_bytes_out`。
Prometheus `/metrics`（Day 21）继续负责实时资源面板，不与 M11 竞争。

### 2.4 模块归属

| 方案 | 结论 |
|---|---|
| 新增 **M11 应用使用分析与运营** | ✅ 关注点独立、生命周期独立、权限独立（`analytics:read`） |
| 塞进 M09 | ❌ 运行态与产品态混表，权限无法区分，M09 已经承担日志+指标 |
| 塞进 M10 应用市场 | ❌ 未上市场的应用也需要统计；M10 是展示层 |

**依赖方向**：M11 ← M02、M08、M09（只读），M11 不反向被依赖；M10/M24 看板通过 M11 的 service 取数。

## 3. 决策

### 3.1 表

| 表 | 关键列 | 说明 |
|---|---|---|
| `m11_visit_events` | `id(bigserial), app_id, deployment_id, ts, method, path, status, duration_ms, bytes_out, ip_hash, ua_family, referer_host, session_id(null)` | 追加型原始事件，**保留 30 天** |
| `m11_app_metrics_daily` | `app_id, day, pv, uv_approx, uv_exact(null), sessions, errors_5xx, p95_ms, bytes_out, cpu_seconds, mem_mb_hours` | 日聚合，PK `(app_id, day)`，长期保留 |
| `m11_app_scorecards` | `app_id, day, score(0-100), grade(A/B/C/D), factors(jsonb), computed_at` | 潜力评分，PK `(app_id, day)` |
| `m11_ingest_cursors` | `source(uniq), inode, offset, updated_at` | 日志增量读取位点（防重复消费） |

- `app_id` 用 `m02_projects.id`（应用 = 项目 + 当前生产部署），避免 market/market 条目导致重复统计。
- `ip_hash = sha256(team_scoped_salt + client_ip)` 取前 16 hex；**不同团队 salt 不同**，杜绝跨团队比对。
- 不采集：请求体、query 里的敏感参数值（只记 key 集合）、明文 IP、完整 UA（只存 family）。
- `m11_visit_events` Day 28 按天建分区 + 清理任务；聚合表很小，永久保留。

### 3.2 采集管线

```
Traefik access log (JSON, 落盘 deploy/traefik/logs/access.log)
   │  Celery beat 每 60s
   ▼
analytics.ingest_traefik   （读 m11_ingest_cursors 的 inode+offset → 增量解析 → 批量 INSERT）
   │  每小时
   ▼
analytics.rollup_daily     （按 app_id+day 聚合，ON CONFLICT 增量累加）
   │  每日 03:00
   ▼
analytics.score_apps       （计算 UV 趋势 / 留存 / 深度 / 稳定 / 资源效率 → score + grade）
```

- 幂等：以 `(source, inode, offset)` 为位点；重复消费由 `(app_id, ts, path, ip_hash)` 唯一索引兜底。
- 容错：单行解析失败计数并跳过（`analytics.parse_errors` 指标），不阻塞整批。
- 日志被轮转（inode 变化）→ 从新文件 0 开始，不重读历史。

### 3.3 潜力评分（透明公式，不做黑盒）

```
score = 100 × (0.30·trend + 0.20·retention + 0.20·depth + 0.15·stability + 0.15·efficiency)

trend      : 近 7 日 UV 相对前 7 日 UV 的增长率，线性映射（-50% → 0，+50% → 1）
retention  : 近 7 日回访用户占比（有 exact 用 exact，否则用 uv_approx 近似）
depth      : clamp(人均 PV / 8, 0, 1) × 0.6 + clamp(人均会话时长 / 300s, 0, 1) × 0.4
stability  : 1 - min(5xx 率 / 0.05, 1)          （错误率 ≥5% 时该项为 0）
efficiency : 团队内「每 UV 的 CPU·秒 + 内存 MB·h」分位数取倒数（越省分越高）
```

| grade | 区间 | 建议动作（UI 直出，不代替人决策） |
|---|---|---|
| A | ≥ 80 | 加大投入：立项迭代、加资源、推广 |
| B | 60–79 | 保持运行，观察趋势 |
| C | 40–59 | 观察：30 天无改善则提示归档 |
| D | < 40 | 建议下线：保留一个版本供回滚 |

- 权重存在 `m02_project_configs`（key `analytics.score_weights`），允许团队按业务调整。
- `factors` 落原始值与归一化值，**看板必须能展开看到每一分怎么来的**——不可解释的分数不会被采纳。
- 数据不足（PV < 50/周）时输出 `grade=null` + `insufficient_data`，**不允许**用小样本凑一个分数。
- 评分不参与任何自动删除/自动下线动作（V1.0 只建议，不执行）。

### 3.4 API（完整定义见 `API_CONVENTIONS.md`）

```
GET  /api/v1/apps/{project_id}/analytics?range=24h|7d|30d   时间序列 + 汇总
GET  /api/v1/analytics/overview?range=7d                    团队内全部应用，按 score 排序
GET  /api/v1/apps/{project_id}/scorecard                    因子分解 + 建议动作
GET  /api/v1/apps/{project_id}/analytics/export?format=csv  导出（不含 ip_hash）
POST /api/v1/analytics/recompute                            202 + Job，重算指定区间
```

权限：`analytics:read`（owner/admin/member）、`analytics:export`（owner/admin）。viewer 只能看概览卡片，看不到明细。

### 3.5 保留与隐私

- 原始事件 30 天；日聚合永久；评分永久（每日一行，可看历史趋势）。
- 不存明文 IP / 完整 UA / 请求体；`ip_hash` 团队内加盐。
- 导出 CSV 不含 `ip_hash`、`session_id`。
- 团队隔离：所有查询强制 `team_id` 过滤（与 ADR-011 一致），跨团队 404。

## 4. 后果

**正面**

- 上线应用的「有没有人在用」变成可查事实，而不是凭感觉；「要不要继续做」有可解释依据。
- 零侵入：任何应用（含非 AI 生成、用户自建）都被统计，因为流量必经网关。
- 为 V3.0「自主运营」预埋数据：评分与趋势就是自动决策的输入。

**负面 / 代价**

- Traefik 必须在 Day 16 就打开 access log 并落到共享卷（改一行配置，但忘了几天的数据就补不回来）。
- UV 在无 cookie 时是近似值，会对「小样本应用」给出偏低的留存；已用 `insufficient_data` 兜住。
- 每小时 rollup + 每日评分是新的定时任务，Day 27 的「任务恢复」需要把它们纳入（漏跑要能补算）。
- 存储：日 PV 百万级时 `m11_visit_events` 30 天约几 GB，Day 28 必须做分区/清理。
- 日志格式是 Traefik 的 JSON 结构，升级 Traefik 大版本要回归解析器（解析失败不能静默：要报警）。

## 5. 落地安排

| 时间 | 内容 |
|---|---|
| Day 16 | Traefik 打开 access log（JSON）落到共享卷 —— 否则后续数据补不回来 |
| Day 17 | M11 建表 + `ingest_traefik` + `rollup_daily`；「应用使用」基础接口 |
| Day 20 | `analytics:read` / `analytics:export` 权限接入 |
| Day 21 | 与成本数据并排展示：AI 成本 vs 使用量（每 UV 成本） |
| Day 23 | 应用市场卡片展示「本周访问 / 用户数 / 评分」 |
| Day 24 | **运营看板**：团队总览、每个应用的潜力评分与因子分解、判定建议 |
| Day 28 | 分区与清理；日志解析失败告警 |
