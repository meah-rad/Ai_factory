# ADR-37：模型成本快照与 Prometheus 观测

- 状态：已采纳（Day 21）
- 日期：2026-12-07

## 背景

Day 7 起 `m04_usage_events` 只记录 token 与状态，没有金额；Day 17 的 M11 只看访问量（PV/UV），
回答不了“这个项目烧了多少钱、每个 UV 摊多少 AI 成本”。Day 21 要求：调用记录、Token/费用聚合、
失败记录、按 Agent/项目归因，以及 Prometheus `/metrics` 暴露实时资源与模型消耗。

约束：

- 不能为了成本引入新的“模型价格表”并让每次调用反查——供应商的模型清单本来就在
  `m04_providers.models`，价格跟着模型走；
- 历史账单不能因为以后改价被重算；
- M04 不能反向依赖 M03（分层铁律），但又要按 Agent 聚合；
- Prometheus 抓取是只读、高频的，不能把团队/项目明细暴露成公开指标。

## 决策

1. **价格放在 `ModelSpec`**：`models(jsonb)` 的每一项增加
   `input_usd_per_1m` / `output_usd_per_1m`（美元/百万 token，默认 0）。
   0 表示“未配置价格”，按 0 计，不猜价格。
2. **成本在调用时快照**：`m04_usage_events` 增加 `cost_usd NUMERIC(14,6)`，
   由 `estimate_cost_usd(prompt_tokens, completion_tokens, 单价…)` 计算后写入。
   后续改价只影响新调用，历史记录不变。
3. **Agent 归因用快照，不建外键**：事件增加 `agent_id UUID`（无 FK）与
   `agent_name VARCHAR(128)`。Agent 删除或改名不影响历史账单，M04 也不必依赖 M03。
4. **Prometheus 端点手写文本**：`GET /metrics` 由 `app/api/metrics.py` 输出
   `aif_containers_live`、每个运行中容器的 CPU/内存、以及近 24h 的
   `aif_model_{requests,tokens,cost_usd}_total_24h{model=...}`。
   不引入 `prometheus_client`（指标少、少一个依赖、测试可直接断言文本）；
   `METRICS_ENABLED=false` 时返回 404。指标按模型聚合，不含团队/项目标识。
5. **交叉视图由 M11 组装**：`GET /projects/{id}/cost-view` 同时读 M11 的 PV/UV 与
   M04 的项目成本；M11 → M04 是单向调用，M04 不感知 M11。
6. **按项目归因依赖调用方传 `project_id`**：Agent 的 `/run` 已支持 `project_id`；
   M12 生产流水线传项目 id。未传项目的历史调用计入团队总量，不计入项目成本。

## 后果

- 迁移 `0020_add_usage_cost_and_agent.py` 增加三列、一个非负约束与两个索引；
  旧事件成本为 0，需要时可按当时价格回填，但不自动回填。
- 费用是“估算”而不是账单：网关可能改写 token 计数（Day 6 实测 A6API 把 18 字提示
  计成 3468 token），因此界面标注“估算值”，定价责任在配置者。
- `/metrics` 默认内网开放，不做鉴权；公网部署必须显式关闭或在前置代理层限制来源。
- 前端 Provider 表单支持输入/输出单价；项目用量页展示每 UV 的 AI 成本，
  为 Day 24 的投入产出判断提供右半边数据。

## 验证

- `tests/test_day21_usage_metrics.py`：计价公式、0 价格、价格字段落库、标签转义。
- `scripts/check-day21.ps1`：gpt-6-sol 真实调用一次，断言用量成本 > 0、按 Agent 归因、
  事件含成本、项目 cost-view 非零、`/metrics` 含四类指标。
- `alembic check` 无漂移；`scripts/check.ps1` 第 25 步执行上述自检。
