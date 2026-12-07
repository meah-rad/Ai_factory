# Handoff — Day 21（模型与成本管理）

日期：2026-12-07 · 状态：已交付并验收

## 1. 交付内容

| 能力 | 落点 |
|---|---|
| 模型价格 | `m04_providers.models` 每项 `input_usd_per_1m` / `output_usd_per_1m` |
| 调用成本快照 | `m04_usage_events.cost_usd NUMERIC(14,6)`（迁移 0020） |
| Agent 归因 | `agent_id` / `agent_name` 快照列（无外键，M04 不依赖 M03） |
| 用量查询 | `GET /providers/usage?project_id=`；`GET /providers/usage/events`（过滤 + 分页） |
| 项目成本视图 | `GET /projects/{id}/cost-view?range=24h\|7d\|30d`（M11 单向读 M04） |
| Prometheus | 根路径 `GET /metrics`：容器实时资源 + 近 24h 按模型请求/token/成本 |
| 前端 | Provider 单价输入、24h 成本与最近调用、项目用量页成本卡（三语 25 key） |
| 验收 | `tests/test_day21_usage_metrics.py`（8）、`scripts/check-day21.ps1`、`check.ps1` 第 25 步 |

## 2. 实测证据

- `scripts/test.ps1`：**128 passed**。
- `scripts/check-day21.ps1`（gpt-6-sol 真实调用一次）：
  `usage requests=1 tokens=3510 cost=0.003531`；
  事件 `model=gpt-6-sol tokens=3510 cost=0.003531`；
  项目视图 `ai=0.003531 per_uv= pv=0`（该测试项目没有访问量，per-UV 正确为 null）；
  `/metrics` 29 行，含 `aif_containers_live`、`aif_model_requests_total_24h`、
  `aif_model_tokens_total_24h`、`aif_model_cost_usd_total_24h`。
- `alembic current` = 0020 (head)，`alembic check` 无漂移。
- `check-i18n`：777 keys；`lint-imports`：`Contracts: 23 kept, 0 broken`。
- backend/frontend 镜像已重建并 healthy。

## 3. 实现要点

1. **价格随模型走**：不建独立价格表；`ModelSpec` 增加两个价格字段，0 表示未计价，
   不猜价格。创建/更新 Provider 时 `_models_payload` 保留价格。
2. **成本在调用时快照**：`estimate_cost_usd(prompt×输入 + completion×输出)/1e6`，
   6 位小数；失败调用也写事件、成本 0。改价只影响之后的调用。
3. **Agent 归因不建外键**：事件存 `agent_id/agent_name` 快照，Agent 删除/改名不影响历史。
4. **M11 组装交叉视图**：`project_cost_view` 同时读 M11 汇总与 M04 成本；
   门槛 `analytics:read` detail（viewer 仍不能看项目用量明细）。
5. **Prometheus 手写文本**：不引入 `prometheus_client`；`METRICS_ENABLED=false` 时 404；
   指标按模型聚合，不含团队/项目标识。
6. **按项目归因依赖调用方传 `project_id`**：Agent `/run` 已支持；M12 生产流水线传项目 id。

## 4. 已知问题

- 旧用量事件成本为 0（迁移前没有价格），不自动回填；需要时按当时价格人工回填。
- 成本是估算，不等于供应商账单；网关改写 token 计数时偏差会放大。
- `/metrics` 默认内网开放、无鉴权；公网部署必须关闭或在前置代理限制来源。
- 未接 Prometheus Server / Grafana（Compose 中未部署），端点先就绪。
- 没有预算告警与按项目/Agent 的配额；只有事后聚合。
- 未传 `project_id` 的调用只计入团队总量，不计入项目成本。

## 5. 下一步（Day 22）

模板中心：`crud-admin` / `data-insight` / `internal-tool` 三模板，导入/复制/初始化/
关联 Skill；模板内置 i18n 脚手架与 `aif_sid` 访问标识 cookie，让新应用能产出精确 UV。
