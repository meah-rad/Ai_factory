# ADR-022：Agent 采用「定义 + 不可变版本」，运行时锁定版本

- 状态：已采纳（Day 7，2026-12-03）
- 相关：`backend/app/modules/m03_agents/`、`m03_agents` / `m03_agent_versions` / `m03_agent_runs`、ADR-021

## 1. 问题

Agent 的行为由一组**行为字段**定义：system prompt、输出结构（JSON Schema）、温度、`max_tokens`、
`max_steps`、绑定的 skills 与 tools。这些字段在实践中会被反复调整 —— 改一句 prompt、放宽输出结构、
把 `max_tokens` 从 2048 调到 4000。

如果 Agent 只有一行可变记录，那么「三天后回看这条运行记录」时就无法知道它当时用的是哪一版 prompt：
运行结果不可复现，出了问题也不能归因到具体改动。反过来，如果每次运行都整行复制一份 Agent，
版本又失去意义（改一次名字就产生一个新版本）。

另一个现实约束：执行一次 Agent 可能要几十秒（推理模型实测 60 秒以上），期间用户完全可能去改这个 Agent。

## 2. 决策

### 2.1 定义与版本分表

- `m03_agents`：身份与元数据 —— name、role、description、provider、model、`current_version`、enabled。
- `m03_agent_versions`：行为字段快照 —— `system_prompt`、`output_schema`、`temperature`、`max_tokens`、
  `max_steps`、`skills`、`tools`，`uq(agent_id, version)`。
- 只有 **行为字段真的变化** 才追加新版本并推进 `current_version`；改名、换供应商、换模型、启停**不产生版本**。

### 2.2 运行时锁定版本

`run_agent` 一开始就取快照（agent id / name / model / provider_id / version），后续所有调用都用快照里的值，
并把 `agent_version` 写进 `m03_agent_runs`。因此：跑的过程中改 Agent，不影响本次执行；每条运行记录都能对应到确定的一版。

### 2.3 不建 `current_version_id` 外键

用 `current_version` 整数 + `uq(agent_id, version)` 表达「当前版本」。理由是 `agents.current_version_id → agent_versions.id`
与 `agent_versions.agent_id → agents.id` 构成循环外键，建表顺序、删除语义（`ON DELETE CASCADE` 循环）都变复杂，
而收益只是省一次 `WHERE version = current_version` 的查询。

### 2.4 四角色模板是只读常量，不预置数据

Planner / Architect / Coder / Tester 的 prompt 与 tools 定义在 `service/templates.py`，通过
`GET /agents/templates` 给前端做「从模板创建」。**不预置成 Agent 数据**：模板必须引用团队各自的供应商与模型，
预置数据在「团队还没配供应商」时必然是一堆不可用的坏行；而且模板更新要与代码一起评审。

### 2.5 结构化输出的失败分类

`output_schema` 非空时，追加一条「只输出 JSON」的系统消息，平台负责剥离 ``` 围栏并截取首尾花括号。
失败分两类，必须区分：

| 现象 | 归因 | 处理 |
|---|---|---|
| `finish_reason == "length"`，JSON 停在半截 | 输出被 `max_tokens` 截断 | 422 `AGENT_OUTPUT_INVALID`，`details.hint` 明确要求调大该 Agent 的 `max_tokens` |
| `finish_reason != length`，仍解析不出 JSON | 模型没有按 schema 输出 | 同样 422，但 `details.preview` 给出前 500 字符 |

不区分的后果实测过：`glm-5.3-flash`（推理模型）在 `max_tokens=1500` 时必然截断，
统一报「输出不是 JSON」会把人引向「换模型 / 改 prompt」，而真正的问题只是上限太小。

## 3. 被否方案

| 方案 | 否掉的原因 |
|---|---|
| Agent 单行可变（不存版本历史） | 运行记录无法归因到具体 prompt，问题不可复现 |
| 每次运行整行复制 Agent | 改名也会产生「版本」，版本历史被噪声淹没；且运行表与定义表冗余 |
| `agents.current_version_id` 外键 | 循环外键，建表与删除语义复杂 |
| Agent 定义写死在代码里 | 用户改一句 prompt 就要发版；团队之间的差异无法表达 |
| 预置四个内置 Agent 数据 | 团队未配置供应商时是坏数据；模板演进要跟着迁移走 |
| 把「截断」并入「格式错误」 | 归因错误，见 §2.5 的实测 |

## 4. 后果与代价

- **加一次写操作**：每次改行为字段都要插一行版本 + 更新 `current_version`（同一事务）。
- **删除即失去历史**：`m03_agents` 删除级联删掉版本与运行记录。V1.0 接受 —— 需要保留的应当是「用 Agent 产出的东西」（任务、代码、构建），
  不是 Agent 本身的试验痕迹；若将来要审计留存，改成软删除即可（M02 已有先例）。
- **模板与实例可能漂移**：用户创建后改了 prompt，模板再更新不会回溯影响已创建的 Agent —— 这是有意的。
- **没有工具循环**：`max_steps` 已入库但 Day 7 只跑单轮；工具循环与 `m03_agent_run_steps` 随 Day 8–9 的调度一起落地。
- **运行不可取消**：一次执行就是一个 HTTP 请求周期，客户端断开不会中止上游调用；Day 8 起改成本地任务 + 轮询。
