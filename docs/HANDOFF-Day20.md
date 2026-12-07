# Day 20 交接 — 团队权限与项目成员白名单

> 目标（ROADMAP Day 20）：项目/API Key/Skill/应用四级权限，成员权限差异可验证；
> 新增 `analytics:read`（viewer 限概览）与 `analytics:export`（owner/admin）两档。
> 日期：2026-12-07。状态：**已完成**（check-day20 与全量自检通过）。

## 1. 这次交付了什么

| 项 | 内容 |
|---|---|
| 项目白名单 | `m02_project_members`（迁移 `0019`），`editor` / `viewer` 两角色；有成员行后名单外 404 |
| 统一判权 | `m02_projects/service/project_access.py`：团队矩阵 ∩ 项目角色，owner/admin 旁路 |
| 部署权限 | `deploy:execute` 从 `project:write` 拆出；部署目标/部署/回滚/启停都要求它 |
| 分析两档 | viewer 只能读 scorecard（`analytics:read` summary）；CSV 导出仅 owner/admin（`analytics:export`） |
| 项目成员 API | `GET/POST /projects/{id}/members`、`PATCH/DELETE /projects/{id}/members/{user_id}`（`team:manage`） |
| 前端 | `/settings/team` 团队成员页；`/projects/{id}/members` 项目成员页；按角色隐藏开发/生产/部署入口 |
| 验收 | `scripts/check-day20.ps1`；`scripts/test.ps1` 119 passed；`check.ps1` 24 步 |

## 2. 实测证据（2026-12-07）

```
Day20 自检通过
自检全部通过 ✅（scripts/check.ps1 24 步，2026-12-07）
check-day19：run=fa05e91d-e6d0-4836-b335-57467ab915de，八段 succeeded，81s / 44008 tokens
```

全量自检中 Day18 回滚、Day19 端到端生产与 Day20 权限均在同一次运行通过；
`scripts/test.ps1` = 119 passed；`check-i18n.ps1` = 756 keys（zh-CN/en/vi）。

覆盖：viewer 建项目 403、写 Skill 403、改部署目标 403、usage 403、scorecard 200、
export 403；member 建项目 201、写 Skill 201、写 Provider 403、部署 403、usage 200、
export 403；admin 写 Provider 201、设部署目标 200、导出 200；项目白名单外成员 404、
owner 200、项目 viewer 可读不可写、项目 editor 可写但仍不能部署、移除后 404、
跨团队 404。

## 3. 实现要点

- `require_project_permission` 先走团队 `require_permission`（非成员 404），再加载项目，
  owner/admin 直接放行；项目无成员行放行；名单外 404；项目角色 cap 不足 403。
- 项目列表对非 owner/admin 用 `visible_to_user_id` 过滤，避免“列表能看到、点进去 404”。
- `ProjectMember.role` 服务端默认 `viewer`；成员管理目标必须已是团队成员。
- `deploy_service` 的五个入口统一改为 `deploy:execute`；构建保持 `project:write`。
- M11 scorecard 只返回 score/grade/day/computed_at；CSV 只含聚合列。
- 前端 `useTeamRole` 读取 `/auth/me` 并缓存，只用于显示；后端仍是唯一判权方。

## 4. 已知问题 / 取舍

1. **项目成员行保留**：成员被移出团队后，项目成员记录不级联删除；团队矩阵先拒绝，
   重新加入团队后原项目角色会恢复。若需要“移出即清空项目角色”，可在后续加清理任务。
2. **API Key 仍未做细粒度 scope**：当前 API Key 继承用户权限；Day 20 的“API Key 权限”
   落在“用 API Key 调用时同样走团队∩项目判定”，没有单独的 key scope。
3. **项目成员页无分页**：团队成员量级小，一次返回全部；超过几百人再分页。
4. **scorecard 为空时**返回 200 + 空字段，不区分“未计算”；Day 21 成本管理会补。
5. **成员页入口**在项目详情页，不隐藏 members 链接；无权限用户点进去只会看到只读列表。

## 5. 下一步（Day 21）

按 ROADMAP：模型与成本管理——调用记录、Token 统计、费用估算、按 Agent/项目聚合、
失败记录；Prometheus `/metrics` 暴露实时资源；项目成本 vs 使用量交叉视图。
