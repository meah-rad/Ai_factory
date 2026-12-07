# Day 23 交接：应用市场

- 日期：2026-12-07
- HEAD 前置：Day 22 模板中心
- 相关：`docs/architecture/ADR-039-app-market.md`

## 1. 交付

| 能力 | 位置 |
|---|---|
| 市场条目表 | `m10_market_apps`（`backend/app/modules/m10_market/models/market.py`） |
| 上架/修改/下架/复制 | `backend/app/modules/m10_market/service/market_service.py` |
| API | `GET/POST /market/apps`、`GET/PATCH /market/apps/{id}`、`POST .../delist|relist|clone` |
| 周环比 | M11 `/analytics/team` 的 `uv_prev_week` / `wow_pct` |
| 前端 | `/market` 页、`frontend/lib/market.ts`、顶栏入口 |
| 自检 | `scripts/check-day23.ps1`（check.ps1 第 27 步） |

## 2. 实测

`check-day23` 用 `crud-admin` 模板实例化项目，构建、部署、上架；市场列表/搜索/详情、
复制安装、下架与重新上架、私有条目对另一成员 404 全部通过。

## 3. 实现要点

- M10 不依赖 M11：前端并行请求市场与分析接口，按 `project_id` 合并卡片。
- 私有条目仅发布者与 owner/admin 可见；其他人列表不可见、详情 404。
- 上架是 upsert；同一项目只保留一条。
- 复制创建独立项目并写源文件快照，最多 200 个文本文件。
- `view_count` 在详情接口自增，`install_count` 在复制成功时自增。

## 4. 已知限制

- 查看计数按请求计，未按 `aif_sid`/IP 去重。
- 市场卡片没有分页；条目多时一次返回（当前限制 100）。
- 没有“下架通知”或审核流；发布者/有写权限的成员可直接上架。
- 复制不复制部署记录与模型配置，只复制工作区文件。

## 5. 下一步（Day 24）

开发过程可视化 + 运营看板：任务 DAG 实时视图、Agent 步骤/Token/耗时、失败重试轨迹，
以及运营看板（PV/UV/评分/成本）合并展示。
