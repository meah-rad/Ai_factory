# Day 22 交接：模板中心

> 日期：2026-12-07 · 提交：见 `git log -1` · ADR：`docs/architecture/ADR-038-template-catalog.md`

## 交付

| 能力 | 状态 | 证据 |
| --- | --- | --- |
| 三个内置模板（CRUD/洞察/内部工具） | ✅ | `GET /templates` 返回 3 个 `is_builtin=true` |
| 模板详情与 8 文件清单 | ✅ | `GET /templates/crud-admin`，8 files |
| 从模板创建项目 | ✅ | `check-day22.ps1` 生成 `d22-crud-*`，8 文件 + Git head |
| 模板项目可直接构建/部署 | ✅ | 构建 succeeded、部署 deployed、端口返回「客户管理后台」 |
| `aif_sid` + `/api/beacon` | ✅ | 响应 `Set-Cookie: aif_sid=`，beacon 204 |
| 复制为团队模板 | ✅ | key `crud-admin-team`，列表可见且 `is_builtin=false` |
| 套用到已有空项目 | ✅ | `internal-tool/initialize` 写入 8 文件；重复套用 422 |
| 未知模板 404 | ✅ | `TEMPLATE_NOT_FOUND` |
| 三语前端 `/templates` | ✅ | zh-CN/en/vi，键集合 790 |
| 迁移 0021 | ✅ | `alembic current` = 0021 |

## 实现要点

- 内置模板：`backend/app/modules/m10_market/service/catalog.py`（代码常量）。
- 团队模板：`m10_templates`，复制时保存完整 `files` 快照（ADR-038）。
- 服务：`template_service.instantiate/initialize/copy_template` 复用 M02 建项目、
  M06 写文件/提交、M05 解析 Skill。
- 前端：`frontend/app/[locale]/templates/page.tsx`，顶栏新增「模板」。
- 自检：`scripts/check-day22.ps1`，已接入 `scripts/check.ps1` 第 26 步。

## 已知问题

1. 团队模板暂无删除/改名接口，Day 23 市场再做生命周期。
2. `initialize` 以“除 `.gitignore` 外为空”为条件，不检查未跟踪的隐藏文件。
3. 模板正文随详情接口返回，文件很大时响应会偏大（当前 8 文件约 15 KB）。
4. `aif_sid` 只覆盖 Day 22 之后的模板应用，旧应用仍是 IP 哈希近似 UV。
5. 模板项目默认 `tech_stack.backend=python`，其他语言模板要等后续扩展。

## Day 23 起点

应用市场：`m10_market_apps`、上架/下架、搜索、安装、团队共享；卡片数据取 M11
`team_overview` 的访问人数/周环比/潜力评分，M10 只展示不计算。
