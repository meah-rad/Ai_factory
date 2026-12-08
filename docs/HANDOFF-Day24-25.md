# Day 24 / Day 25 交接：开发可视化、运营看板与项目级 Skill 复用

- 日期：2026-12-07
- 基线：Day 23（`5ae9bd0`）
- 对应决策：`docs/architecture/ADR-040-develop-visibility-and-ops-dashboard.md`

## 交付

| 范围 | 内容 |
| --- | --- |
| 开发可视化 | DevStep 起止时间、总耗时、总 Token、当前 stage/Agent、每步耗时与错误；develop 页直接可见 |
| 运营看板 | `GET /analytics/overview`：团队全部应用、PV/UV/错误率/P95/资源/成本、因子分解、A/B/C/D 建议、24h/7d/30d |
| CSV 导出 | `GET /analytics/overview/export`，仅 `analytics:export`，不含 `ip_hash`/`session_id` |
| 单应用详情 | 项目 usage 页复用 range 与成本/因子数据；市场卡片合并 M11 指标 |
| 项目 Skill | `m05_project_skills` 绑定/固定版本/启停/解绑；解析结果写入 `DevRun.skill_snapshot` |
| 增量开发 | `DevRunCreateIn.requirement_id` + `incremental`；读取工作区文本上下文与项目 Skill；记录 `base_commit` |
| 权限 | 项目 Skill 读写走项目 ACL；看板 viewer 只看可见项目；导出仅 owner/admin |

## 数据与迁移

- `0023_add_project_skills_and_dev_iteration.py`：新增 `m05_project_skills`，给 `m03_dev_runs`
  增加 `requirement_id` / `base_commit` / `skill_snapshot` / `incremental`，给 `m03_dev_steps`
  增加 `started_at` / `finished_at`。

## 验证

- `scripts/check-day24.ps1`：运营看板汇总、CSV、项目 Skill 绑定/固定/跨团队 404、
  带需求与增量的开发运行（创建后取消）、解绑后列表。
- `scripts/test.ps1`：150 passed（新增 9 个纯函数/契约用例）。
- 全量 `scripts/check.ps1` 第 28 步接入 Day 24。

## 已知问题

1. `overview` 实时算分，项目多时需要缓存/预聚合（Day 28）。
2. CSV 目前全量导出，未分页。
3. 增量上下文只看文本文件，二进制/大文件会被跳过。
4. ~~开发页尚未展示历史运行列表（当前 run 详情已完整）。~~ 已补：最近 20 次运行、点击切换、增量/错误标记。
5. ~~`check-pipeline.ps1` 仍引用不存在的 `/pipelines/*` 路由，不在自检链路内。~~ 已于 2026-12-08 删除；端到端链路统一由 `scripts/check-day19.ps1` 覆盖。
