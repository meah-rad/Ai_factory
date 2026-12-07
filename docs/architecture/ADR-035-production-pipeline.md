# ADR-035 一键生产流水线（M12）

- 状态：已采纳（Day 19）
- 日期：2026-12-07
- 相关：ADR-018（需求栈）、ADR-024（Agent 运行时）、ADR-030（测试中心）、
  ADR-032（应用构建与部署）、`backend/app/modules/m12_production/`、`scripts/check-day19.ps1`

## 背景

到 Day 18，平台已经能分别完成：写需求、四角色 Agent 开发、测试、构建镜像、部署、
运行分析。但每一步都要人手动触发，项目页上是七个彼此独立的入口。Day 19 要回答：

1. 谁来把八段串起来，失败时能不能看出是哪一段断的？
2. 编排层要不要重写开发/测试/构建？还是复用已有模块？
3. 后台任务可能跑几十分钟，权限与团队上下文怎么保证不过期？
4. 失败重试是「从断点继续」还是「整条重来」？
5. 「可访问验证」验证到什么程度才算生产成功？

## 决策

### 1. 新建 M12，做纯编排，不重写下游

新增 `backend/app/modules/m12_production/`。一条 `ProductionRun` 固定八段：

```
requirement → prd → tasks → develop → test → build → deploy → verify
```

| 段 | 实现 | 不做什么 |
|---|---|---|
| requirement | 校验需求、建 Run 与 8 条 Step | 不调用模型 |
| prd | M03 Planner Agent，输出 JSON PRD | 不替代 M02 的需求版本（raw_text 不变，PRD 只存 Run） |
| tasks | 从 PRD 归一化出最多 8 条任务 | 不建独立任务表，避免与 M03 内部计划重复 |
| develop | 调 M03 `dev_service.create_dev_run` + 轮询 | 不改 M03 的 plan/design/code/test 逻辑 |
| test | 调 M07 `test_service.start_run` + 轮询 | 不重复跑开发内嵌的单测 |
| build | 调 M08 `release_service.start_build` + 轮询 | 不自己拼 `docker build` |
| deploy | 无 target 时 `upsert_target`，再 `deploy` | 不绕过 M08 的单实例与回滚规则 |
| verify | backend 经 `http://traefik/` 带 Host 头 GET 应用 | 只验证可访问性，不做浏览器级 E2E |

依赖方向仍是「新模块依赖旧模块」：M12 → M01/M02/M03/M06/M07/M08。旧模块不感知 M12。

### 2. 每一步都有记录，失败可归因

`m12_production_runs` 存整条 Run 的状态、当前段、下游 id、Token 合计与错误；
`m12_production_steps` 每段一行，存 `input`/`output`/`tokens`/`error_code`/`error_message`。
前端进度条直接读 `steps`，失败时能展开看到哪一段、哪个下游 run id。

Run 状态：`pending / running / succeeded / failed / cancelled`。
Step 状态：`pending / running / succeeded / failed / skipped`。

### 3. 后台每段重建 Principal

请求对象不能带进几十分钟的后台任务，否则成员被移除、团队切换后权限仍是旧的。
`_run_pipeline` 在每段开始前用 `team_service.build_principal(user_id, team_id)`
从数据库重建 Principal；用户被停用或不再是成员时，Run 以失败结束，而不是继续用旧权限。

### 4. 重试 = 新建一条 Run，整条重来

`POST /production-runs/{id}/retry` 只允许 `failed/cancelled`，新建 Run 复用原需求文本
与 `agent_ids`，不复制旧步骤、不从断点恢复。理由：

- 下游 dev/build/deploy 都有自己的半成品状态，跨模块「断点续跑」需要每个模块都支持，
  复杂度和出错面远大于重跑。
- 重跑能保证「代码、测试、镜像、部署」来自同一次输入，避免新旧产物混用。
- 审计上每次尝试是一条独立 Run，失败原因与 Token 都能对上。

同一项目同时只允许一条 `pending/running` 的 Run（409 `PRODUCTION_RUN_ACTIVE`）。

### 5. 取消在段边界生效

`POST /production-runs/{id}/cancel` 把 Run 置为 `cancelled`；后台在每次轮询下游状态时
检查该标记，抛内部 `ProductionCancelled`，当前段标 `cancelled` 并停止后续段。
不强行杀下游的 dev/build 任务：它们有自己的生命周期与清理逻辑，M12 只停止编排。

### 6. 可访问验证的标准

`verify` 段从 backend 容器访问 `http://traefik/`，带部署域名 Host 头，要求：

- HTTP 状态码 < 500；
- 有非空响应体；
- 在 `production_verify_timeout_seconds`（默认 180s）内成功。

这验证的是「域名 → Traefik → 容器 → 应用」整条链路，而不是只信部署接口返回的
`deployed`。它不替代 M07 的功能测试，也不检查页面视觉。

## 后果与代价

- **正面**：一条接口/页面完成从需求到可访问应用；每段可审计；失败能定位到具体下游；
  权限在长任务中仍然有效；重试语义简单可靠。
- **代价**：
  - 一条 Run 12–25 分钟，占用一个团队的四角色 Agent 与构建/部署资源；当前没有队列，
    同项目靠单活跃 Run 限制，跨项目仍可能并发打满 builder。
  - PRD 依赖 Planner 输出合法 JSON；模型格式波动会导致 `PRODUCTION_AGENT_FAILED`，
    目前只做 code fence/首尾大括号容错，没有第二次修复提示。
  - verify 只做 HTTP 可访问性，不验证业务正确性；真正的功能正确性仍由测试段与 M07 负责。
  - 扩展能力有限：新增一段要同时改状态枚举、步骤初始化、前端进度条与文档。
- **遗留**：
  - 队列/并发上限、按团队配额 → Day 21（成本与资源）一起做。
  - 从失败段继续（而不是整条重跑）→ 暂不做，等有明确的成本压力再评估。
  - 浏览器级 E2E（点击、表单）→ 不在 V1.0 范围。

## 验收

`scripts/check-day19.ps1`：真实注册、建供应商与四角色 Agent、建项目，触发一次生产，
断言八段全部 `succeeded`、下游 id 齐全、`app_url` 返回 200 且含页面文字、生产容器
内存/CPU/PIDs 限制正确、取消/重试可用、跨团队 404。脚本单独跑通并纳入 `check.ps1`。
