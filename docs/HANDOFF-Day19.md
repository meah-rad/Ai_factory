# Day 19 交接 — 端到端生产流水线

> 目标（ROADMAP Day 19）：完成一次**无需人工写代码**的端到端小软件生产。
> 日期：2026-12-07。状态：**已完成**（M12 已合入主干，check-day19 实测通过）。

## 1. 这次交付了什么

| 项 | 内容 |
|---|---|
| 新模块 | **M12 生产编排**：`m12_production_runs` / `m12_production_steps`（迁移 `0018`） |
| 固定八段 | `requirement → prd → tasks → develop → test → build → deploy → verify` |
| API | `POST /projects/{id}/production-runs`（202）、列表/详情、`cancel`、`retry` |
| 后台 | 每段重建 `Principal`；取消在段边界；重试生成新 Run（复用需求/Agent） |
| 复用 | PRD 用 M03 Planner；开发用 M03 开发运行；测试用 M07；构建/部署用 M08；验证走 Traefik |
| 前端 | `/projects/{id}/production` 一键生产页（八段进度、取消/重试、下游链接） |
| 验收 | `scripts/check-day19.ps1`；`scripts/test.ps1` 114 passed；`check.ps1` 23 步 |

## 2. 实测证据（2026-12-07）

```
project=day19-8f47
run=0f8cfc19-1fda-4f65-a0d1-484f995a3602
stage=verify status=succeeded
run status=succeeded elapsed=122s tokens=112520
app_url=http://day19-8f47.apps.localhost
container=aif-app-day19-8f47-v1 limits mem=24427626496 cpu=10000000000 pids=512
Day19 自检通过
```

- 八段全部 `succeeded`，`dev_run_id / test_run_id / build_id / deployment_id / app_url` 齐全。
- 应用返回 200 且含约定文案 `Hello Day19`。
- 容器资源限制与 Day 18 一致（`--memory=23296m --cpus=10 --pids-limit=512`）。
- 取消负例：另一个 run 在 PRD 段被取消，状态 `cancelled`，未进入下一段。
- 重试、跨团队 404、未知 run 404 均通过。

## 3. 实现要点

- `production_service.py` 的 `_run_pipeline` 顺序推进；每段 `_begin_stage → 执行 →
  _finish_stage`，异常统一 `_fail_stage` 写 `error_code/error_message`。
- `_poll_dev / _poll_test / _poll_build / _poll_deploy` 每 3 秒查下游并检查取消。
- PRD 解析兼容 code fence；失败重试一次；仍失败则 `PRODUCTION_AGENT_FAILED`。
- 开发需求 = 原始需求 + PRD（摘要/验收/任务），上限 20000 字。
- 构建前缺 `requirements.txt` 自动补一行注释（模板 Dockerfile 会 `COPY` 它）；
  部署对 `DEPLOY_IMAGE_MISSING` 做 60 秒重试（构建成功到镜像可用的短暂窗口）。
- 验证标准：40 秒内 `GET app_url` 返回 `< 500` 且有响应体。

## 4. 已知问题 / 取舍

1. **速度**：本次 122s 属较快情况；deepseek-flash 波动时单条流水线可能 8–25 分钟。
   长任务没有 SSE，前端每 2.5 秒轮询，页面关掉不影响后台。
2. **取消粒度**：只保证不再进入下一段，不强行中断已在跑的构建/部署（避免半成品容器）。
3. **重试**：整条重跑，不是断点续跑；PRD 会重新生成。
4. **任务 DAG**：`runs.tasks` 目前只作为 PRD 的结构化记录与开发需求补充，未逐任务驱动
   M03 的 `m03_task_nodes`；逐任务编排留到 Day 24（开发过程可视化）。
5. **构建上下文**：用工作区根目录；生成项目若把代码放在子目录，需要自己写 Dockerfile
   或在 Day 20+ 增加 build context 配置。
6. **模型**：默认 `deepseek-flash`；`glm-5.3-flash` 作为 `Loctek-GLM` 回退条目保留。

## 5. 下一步（Day 20）

按 ROADMAP：团队四级权限落地（项目成员白名单、`deploy:execute`、M11 的
`analytics:read/export` 两档）+ 前端成员管理页 + `check-day20.ps1`。
Day 18 的 ADR-034 已给出部署/资源边界，Day 20 只加权限，不改运行链路。
