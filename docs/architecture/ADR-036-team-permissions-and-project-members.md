# ADR-036：团队四级权限与项目成员白名单

- 状态：已采纳（Day 20）
- 日期：2026-12-07
- 相关：ADR-016（分析两档）、ADR-018（项目级成员权限）、ROADMAP Day 20

## 1. 背景

Day 19 之前只有团队角色矩阵（owner/admin/member/viewer），没有项目级可见性，
也没有把“部署”从“写项目”里拆出来。实际结果是：任何 member 都能部署任何项目、
能改模型供应商；viewer 虽然被矩阵限制，但项目列表仍会暴露全部项目。
ROADMAP Day 20 要求“项目/API Key/Skill/应用四级权限，成员权限差异可验证”，
ADR-018 也明确把“只让某人看某个项目”留到 Day 20。

## 2. 决策

### 2.1 团队角色不变，项目成员只做“收窄”

- 团队角色仍是上限：`owner > admin > member > viewer`。
- 新增 `m02_project_members(project_id, user_id, role)`，角色只有 `editor` / `viewer`：
  - `viewer`：`{project:read}`；
  - `editor`：`{project:read, project:write}`。
- **项目一旦有成员行**，非 owner/admin 的团队成员只能看到名单内的项目；名单外统一 404，
  不泄露“项目存在但无权限”。
- **项目没有成员行**时保持向后兼容：仍按团队矩阵可见/可写。
- **owner/admin 永远旁路**项目白名单，避免把自己锁在项目外。
- 有效权限 = 团队权限 ∩ 项目角色权限。团队 viewer 即使被设为项目 editor，也不能写。

### 2.2 部署权限独立

`deploy:execute` 不再隐含在 `project:write` 里。M08 的部署目标、部署、回滚、启停
全部要求 `deploy:execute`；构建仍只要求 `project:write`。这样 member 可以开发/构建，
但不能把东西放到公网入口。

### 2.3 分析两档

- `analytics:read`：项目概览；viewer 只允许 `scope="summary"`，返回 scorecard 的
  score/grade，不返回流量明细。
- `analytics:export`：仅 owner/admin；导出 CSV 只含日粒度聚合字段，
  **不含 ip_hash / session_id** 等可识别字段。
- 项目 usage 详情仍要求 `analytics:read` 的 detail 作用域，viewer 得到 403。

### 2.4 实现边界

- 统一入口 `backend/app/modules/m02_projects/service/project_access.py`：
  `require_project_permission(session, principal, project_id, permission)` 负责
  “团队矩阵 → 项目加载 → 项目白名单 → 项目角色上限”一条链；M02/M06/M08/M11/M12
  在加载项目后调用它，避免各模块各写一套判断。
- 成员管理接口要求 `team:manage`：`GET/POST /projects/{id}/members`、
  `PATCH/DELETE /projects/{id}/members/{user_id}`。
- 前端只做入口隐藏（`frontend/lib/permissions.ts`），后端始终是唯一判权方。

## 3. 迁移

`0019_add_project_members.py`：新增 `m02_project_members`，复合主键
`(project_id, user_id)`，外键 CASCADE，`added_by` SET NULL，`role` 检查约束，
`user_id` 索引。旧数据无需回填：没有成员行就等于“全团队可见”。

## 4. 后果

- 正面：项目可见性可收窄；部署/模型/Skill/导出四类高风险动作有了独立门槛；
  404 语义不泄露项目存在性；旧项目行为不变。
- 代价：每次项目访问多一次成员表查询（已走 `(project_id, user_id)` 主键）；
  项目成员与团队成员是两套名单，UI 需要分别管理；成员被移出团队后，
  项目成员行保留但不再生效（团队矩阵先行拒绝）。
- 未做：API Key 级权限（当前 API Key 只继承用户）、按环境的部署白名单、
  组织级（跨团队）共享。留待后续。

## 5. 验收

- `scripts/check-day20.ps1`：owner/admin/member/viewer 四账号矩阵、项目白名单、
  移除后 404、跨团队 404、项目 editor 仍不能部署、viewer 仅 scorecard、CSV 导出权限。
- `scripts/test.ps1`：119 passed（新增 `tests/test_project_access.py`）。
- 全量 `scripts/check.ps1` 增加第 24 步“权限与项目白名单”。
