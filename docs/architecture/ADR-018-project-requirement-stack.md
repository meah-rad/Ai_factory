# ADR-018 项目中心：需求版本栈 + 状态机 + 软删除 + 配置 KV

- **状态**：已接受（Day 4）
- **日期**：2026-12-03
- **影响模块**：M02（owner）、M03/M06/M08/M11（消费 `assert_project_in_team`）
- **相关**：`API_CONVENTIONS.md` §8 / §9.0，`MODULES.md` M02

---

## 1. 问题

M02 是后面所有模块的宿主：Agent 会话（M03）、工作区（M06）、构建与部署（M08）、使用统计（M11）都以 `project_id` 为外键。它必须同时回答四个问题：

1. **需求会变**：V1.0 的验收场景里，用户会在同一个项目上追加「导出 CSV」「加图表」这类需求，让 AI 继续迭代。如果项目只有一列 `requirement`，改一次就把上一版覆盖掉 —— 既没法回看「当初给的是什么」，也没法回答「这次为什么变了」。
2. **删除要安全**：项目一旦被删，历史构建、Agent 会话、统计记录都会引用了不存在的行。
3. **状态要显式**：不能靠「有没有代码」猜项目在草稿、开发还是已归档；归档必须真的挡住 AI 继续消耗 Token。
4. **配置要演进**：构建参数、默认模型、评分权重这些配置会不断增加；每加一项就 `ALTER TABLE` 在 V1.0 的迭代速度下不可接受。

## 2. 决策

### 2.1 需求是「版本栈」，不是一列文本

`m02_project_requirements` 一项目多行，**只追加、不改写**：

| 列 | 说明 |
|---|---|
| `version` | 从 1 开始，`= 当前条数 + 1`；`uq(project_id, version)` |
| `raw_text` | 用户这一轮的原话，1–20000 字（不做摘要，原文才是审计依据） |
| `prd` | AI 解析出的结构化 PRD（Day 6+ 由 Planner 填），NULL 表示「还没解析」 |
| `source` | `user` / `agent` / `import` —— 区分用户提的需求与 Agent 自己补的假设 |

配套规则：

- `POST /projects/{id}/requirements` 由 `project:write` 保护；项目已归档 → 409 `PROJECT_ARCHIVED`。
- 草稿项目（`draft`）第一次落需求时自动转 `active`：有需求就说明项目真的开工了。
- 项目创建时可带 `requirement`，等价于「创建 + 追加第 1 版」，省一次往返。
- 读接口：`GET /requirements`（版本倒序全量）与 `GET /requirements/latest`（Day 6+ 的 Agent 上下文只取最新一版 + 上一版做 diff）。

**为什么不更新已有行**：需求是历史事实。允许改写会让「AI 为什么写出这个功能」无法追溯，也让后续的多 Agent 辩论、成本归因、回滚失去锚点。改需求 = 追加新版本，这是产品语义而不是实现细节。

### 2.2 软删除 + 部分唯一索引

- 删除写 `deleted_at`，不删行；`DELETE /projects/{id}` 返回 204，之后详情 404、列表不再出现。
- slug 唯一性用**部分唯一索引**：`uq_m02_projects_team_slug (team_id, slug) WHERE deleted_at IS NULL`。

**理由**：`m03_*`、`m08_*`、`m11_*` 将来都以 `project_id` 外键引用项目。物理删除要么级联删掉审计数据，要么留下悬空外键。软删除还让「误删」在 V1.1 有恢复入口（本版只保留行，不做恢复 UI）。
部分索引让删除后的 slug 可以重新使用 —— 用户在列表里看不到它，就不该占着名字。

### 2.3 状态机显式，归档只读

```
draft ──► active ──► archived
  │                     │
  └────► archived       └──► active（恢复）
```

- 允许的流转：`draft→active`、`draft→archived`、`active→archived`、`archived→active`；其余（如 `archived→draft`）返回 422，`details.from/to` 说明原因。
- **归档后只读**：改名称/需求/配置一律 409 `PROJECT_ARCHIVED`。理由是归档在 V1.0 的语义是「这个项目不再让 AI 花钱」，不只是列表分组。
- 意外收益：`archived→draft` 被禁，避免用户在项目已有 Agent 会话/构建后把它退回「还没开工」的假状态。

### 2.4 `tech_stack` 白名单五键

`TECH_STACK_KEYS = frontend / backend / database / runtime / notes`，未知键 422。

JSONB 很自由，自由到「`framework` 和 `frontend` 各写一半」这种拼写错误要到 Day 13 生成 Dockerfile 时才炸。白名单把错误挡在写入时；需要新维度时改一个常量 + 一条迁移即可。

### 2.5 配置用 KV 表 + 点分键，`null` 表示删除

`m02_project_configs(project_id, key, value jsonb)`，`uq(project_id, key)`；`PATCH /projects/{id}/configs` 传 `{"values": {"build.args": {...}, "model.default": null}}` —— **null 删除该键**，其余覆盖。

- 键用点分式（`model.default`、`analytics.score_weights`），加配置不改表结构。
- 一次 PATCH 完成「增/改/删」，前端不需要知道哪个键是新建的。
- 代价：没有列级类型与约束，值写错只能靠消费方校验。V1.0 的配置项少（<20）且都有默认值兜底，值得。

### 2.6 团队隔离与权限

- 路由**不接收 `team_id`**：团队来自 `Principal.active_team_id`（`X-Team-Id` 头解析，非成员即 404）。
- 仓储层只提供 `get(project_id, team_id)`，**没有「只按 project_id 查」的方法**；另一个团队的 id 会走「不存在」分支，返回 404 `PROJECT_NOT_FOUND` 而不是 403 —— 不泄漏「这个 id 存在但不属于你」。
- `DELETE /projects/{id}` 用 `team:manage`（owner/admin）而不是 `project:write`：V1.0 没有 `project:delete` 权限位，破坏性操作必须提到管理员级。

## 3. 被否决的方案

| 方案 | 否决原因 |
|---|---|
| 需求单列 `requirement_text`，每次覆盖 | 无法审计与回滚；Agent 上下文只能看到最后一版，diff 无从生成 |
| 需求存 `m02_project_versions` 里跟代码版本绑死 | 需求变更远早于第一次构建（草稿期就要 PRD），硬绑会在 M03 之前产生空版本 |
| 物理删除 + 级联 | 审计数据一并消失；而且删除是不可逆操作，用户误点无法挽回 |
| 状态用 `is_archived` 布尔 | 表达不了 `draft`；两天后加回「开发中」又要改表 |
| 每类配置一列（`build_args`、`model_default`、…） | 每加一项一次迁移；且大部分项目只用其中两三项 |
| 在 service 里按 `project_id` 查再判断 team | 只要有一处忘记判断就是跨租户泄漏；签名层强制传入 `team_id` 才能编译过 |
| 删除给 `project:write` | 成员（member）能删掉整个项目与历史，权限过大 |

## 4. 后果与代价

- **正面**：需求历史完整可审计；删项目不会破坏 M03/M08 引用；归档能真的省 Token；项目配置演进不需要迁移。
- **代价**：
  - 需求表会长得比项目表快（每轮迭代一行），Day 28 需要按 `created_at` 归档旧版本。
  - 软删除意味着「已删除项目」的数据保留在库里，Day 26 要补一个保留期清理任务（当前不删，等法务口径）。
  - 部分唯一索引在 `deleted_at IS NULL` 上生效：建索引时若出现重复 slug，迁移会直接失败 —— 宁可失败也不要「悄悄少一个唯一约束」。
- **遗留**：
  - 项目恢复 UI（从软删除里找回）→ V1.1。
  - 需求 diff 视图（v1 vs v2 结构化对比）→ Day 13 开发工作区一起做。
  - `tech_stack` 的候选值来自模板中心（Day 22），现在允许自由文本。
  - 项目级别的成员权限（只让某人看某个项目）→ Day 20 与团队权限一起做。
