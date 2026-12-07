# ADR-038：模板中心——内置模板走代码，团队模板走快照

- 状态：已接受（Day 22）
- 日期：2026-12-07
- 相关：ADR-016（使用分析）、ADR-019（工作区）、ADR-032（部署）

## 1. 背景

Day 19 的端到端流水线能从一句需求生成应用，但每个项目都从零开始：没有人知道
“一个能直接构建、部署、测试的 Python 应用”应该长什么样。Day 22 要提供
`crud-admin` / `data-insight` / `internal-tool` 三个经过评审的起点，并让新应用
带上 `aif_sid` cookie，使 Day 24 的 UV 能精确到会话。

## 2. 决策

### 2.1 内置模板是代码常量，不写数据库

三个内置模板放在 `backend/app/modules/m10_market/service/catalog.py`，随代码评审、
版本化和回滚。数据库只存**团队复制出来的模板**（`m10_templates`）。

理由：

- 内置模板必须和构建器、i18n、`aif_sid` 协议一起演进，放数据库会出现“代码升级了、
  模板还是旧协议”的漂移；
- 新团队注册后立刻可用，不需要 seed 脚本或迁移数据；
- 复制出来的团队模板保存**完整文件快照**，之后内置模板升级不会悄悄改变团队已有模板。

### 2.2 模板文件 = 零依赖 Python 标准库应用

每个模板固定 8 个文件：

```
app.py  requirements.txt  README.md  farch.template.json
tests/test_app.py  i18n/zh-CN.json  i18n/en.json  i18n/vi.json
```

- 只用标准库，避免模板项目在构建时还要联网装包；
- `app.py` 自带 `/healthz`、三语页面、`aif_sid` cookie 与 `/api/beacon`；
- 三种 MODE（crud / insight / tool）共用一套骨架，只替换数据函数与渲染函数；
- `README.md` 说明模板约定，Dockerfile 仍由 M08 按 tech_stack 生成，模板不重复维护。

### 2.3 四条入口

| 接口 | 作用 | 权限 |
| --- | --- | --- |
| `GET /templates`、`GET /templates/{key}` | 列表/详情（内置 + 团队） | `project:read` |
| `POST /templates/{key}/instantiate` | 新建项目并写入文件、提交 Git | `project:write` |
| `POST /templates/{key}/initialize` | 已有空项目套模板 | `project:write` |
| `POST /templates/{key}/copy` | 复制成团队模板（键冲突自动加后缀） | `project:write` |

- 内置模板 key 不在 `m10_templates` 中，复制时默认 key 为 `<key>-team`，避免团队模板
  与内置 key 同名后被内置模板遮蔽；
- 实例化时用 M05 按 slug 查团队 Skill，命中的写入项目配置 `template`，
  缺失的只在返回值里报告，不阻断创建；
- `initialize` 只允许项目工作区除 `.gitignore` 外为空，防止覆盖用户代码。

### 2.4 `aif_sid` 与 UV

模板应用第一次响应就种 `aif_sid` UUID cookie（Path=/、Max-Age=1 年、SameSite=Lax），
页面加载后 `navigator.sendBeacon('/api/beacon')` 回传。M11 的 access.log 采集能读到
这个 cookie，用它算精确 UV；没有 beacon 的旧应用继续用 IP 哈希近似。

## 3. 后果

- 模板正文会随 `GET /templates/{key}` 返回（最多几十 KB），团队模板不再额外存一份
  文件元数据表；
- 模板升级不会影响已复制/已实例化的项目，这是有意为之；
- 团队模板删除暂未提供（Day 23 市场再做生命周期）；当前只增不减；
- `m10_market_apps`（市场条目）留到 Day 23，本 ADR 不涉及。
