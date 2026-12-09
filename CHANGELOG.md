# CHANGELOG

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] — 2026-12-08

### Changed — 管理界面改版

- 布局改为「侧边导航 + 面包屑 + 项目页签」三段式：新增 `frontend/components/AppShell.tsx`、`frontend/components/Icon.tsx`、`frontend/lib/appNav.ts`，删除平铺顶栏 `frontend/components/PageHeader.tsx`；公开页（`/`、`/login`、`/register`）不套外壳。
- 导航结构集中在一处：四个分组（项目 / 研发资源 / 分析与洞察 / 团队与安全）+ 项目内十个页签，移动端收纳为抽屉。
- 视觉改为浅色主题，主色 `#2563eb`，卡片/按钮/输入框/徽标/表格统一为 `frontend/app/globals.css` 里的组件类；字号下限提到 13px（正文 15–16px），页头统一 24px 标题 + 15px 说明。
- 去掉了页面里的「Day N」眉标与「返回项目」类重复链接，状态色收敛为 emerald / rose / amber 三种语义色，其余强调色统一用蓝色。
- 修复 `/projects/{id}/builds`、`/deploy`、`/production` 三个页面共 15 处请求漏传 `auth: true` 导致的 401。
- 语言资源新增 `nav`、`projectNav` 命名空间与审计日志时间范围文案，三语共 922 个 key。
- Agent 配置页重排：Agent 列表与配置面板改为上下结构，「从模板创建」变成页头按钮打开的对话框（不再与团队 Agent 分栏抢位置）；选中 Agent 后可分「基础 / 提示词与输出 / 能力绑定 / 试跑与历史」四页签修改名称、描述、供应商、模型、温度、max_tokens、max_steps、提示词、输出结构、Skill 与工具，保存即生成新版本；原来的「执行 Agent」区块更名为「试跑与历史」并说明它只是单次调试，真正的开发走项目「一键生产」。

### Fixed — 一键生产卡在「开发」阶段（DEV_AGENT_MISSING）

- 内置 Agent 模板的 `tools` 全部是空数组，用户「从模板创建」后不做修改，Coder 拿到空工具集，一键生产在开发阶段被 `dev_service.CODER_REQUIRED_TOOLS` 拒绝。
- `backend/app/modules/m03_agents/service/templates.py`：Coder 模板预置 `read_file / write_file / list_dir / run_command`，Tester 预置 `read_file / list_dir`；`list_templates()` 改为深拷贝（原先 `dict(item)` 浅拷贝，调用方 append 会污染模板常量）。
- `frontend/app/[locale]/settings/agents/page.tsx`：切换模板时把 `tools` 一并填进表单（之前只回填 prompt 与 JSON Schema）。
- `backend/app/modules/m03_agents/service/dev_service.py`：`DEV_AGENT_MISSING` 的文案直接列出缺失的工具与修复入口，用户不用翻日志就知道该勾哪几个。
- `tests/test_agent_templates.py`：模板契约测试，防止 Coder 模板再退回空工具集。

### Added — Day 29–30（V1.0.0 发布）

- `docs/DEPLOYMENT.md`：干净主机安装、启动、备份/恢复、日志轮转、升级、安全默认值与排障。
- `docs/USER_GUIDE.md`：角色/项目白名单、生产、部署回滚、分析、审计与 FAQ。
- `docs/DEMO.md`：15 分钟演示线、话术与纯命令行版本。
- `docs/RELEASE_NOTES-v1.0.0.md`：V1.0 能力、验收证据、升级说明、已知限制。
- `docs/openapi.json` 与 `scripts/export-openapi.ps1`：OpenAPI 3.1 快照，可重复导出。
- `scripts/clean-deploy-acceptance.ps1`：独立 Compose 栈（独立容器/卷/网络/端口）从零安装验收，结束自动清理，不影响主栈。
- `scripts/check-day29.ps1`：空库注册→团队→供应商→四角色 Agent→项目→八段生产→应用 200→资源限制。
- 平台版本统一 `1.0.0`（`APP_VERSION`、镜像 tag、`frontend/package.json`）；仓库 tag `v1.0.0`。
- 干净部署实测：`project=day29-136d`、`elapsed=118s`、`tokens=157419`，7 服务 healthy，页面 200。

### Added — Day 28

- `scripts/bench_day28.py`：纯标准库小并发压测，api（默认 120 请求/6 并发）与 hosts（经 Traefik，24 请求/4 并发）两种模式。
- `scripts/rotate-traefik-log.ps1`：copy-truncate 轮转 Traefik access.log，保留 3 份并校验活动文件为 0 字节。
- `/metrics` 增 `aif_traefik_access_log_bytes/_present/_alert` 与 `aif_traefik_parsed_lines/_malformed_lines/_unmatched_lines`；`TRAEFIK_LOG_ALERT_BYTES` 默认 50MB。
- `POST /analytics/retention {days}`（owner/admin）：删除 `m11_visit_events` 中早于保留期的数据，返回 removed/cutoff。
- 迁移 0025：`ix_m02_projects_team_created`，支撑团队项目列表按创建时间分页。
- `scripts/check-day28.ps1` 与 `tests/test_day28_perf.py`；复用已有应用镜像（唯一 tag + 构建记录），不新增镜像层。
- `docs/architecture/ADR-043-performance-and-log-retention.md`、`docs/HANDOFF-Day28.md`。

### Added — Day 27

- 启动恢复：graph/dev/production/deploy 的孤儿 running 记录统一标失败（`GRAPH_INTERRUPTED`、`DEV_RUN_INTERRUPTED`、`PRODUCTION_INTERRUPTED`、`DEPLOY_INTERRUPTED`），不自动续跑。
- `POST /dev-runs/{run_id}/retry`：复制原运行参数新建一次开发运行，历史不被覆盖。
- 运行采样器对 deployed 且异常退出的容器自动 `restart`，300s 冷却；`stopped` 不自动拉起。
- M11 `POST /analytics/backfill` 与启动补算最近 2 天，支持按区间重跑 `rollup_daily`/`score_apps`。
- `scripts/backup-db.ps1`：pg_dump custom-format、`pg_restore -l` 校验、保留 7 份；`backups/` 不入库。
- `docs/architecture/ADR-042-recovery-and-backup.md`、`docs/HANDOFF-Day27.md`、`scripts/check-day27.ps1`、`tests/test_day27_recovery.py`。

### Added — Day 26

- m01_audit_logs 审计日志：变更请求中间件、登录成功/失败显式记录、GET /audit-logs（team:manage、团队隔离）、/settings/audit 前端页。
- 文件访问拒绝 Windows 盘符（WORKSPACE_PATH_ESCAPE）；应用容器默认 --cap-drop ALL --security-opt no-new-privileges:true。
- docs/architecture/ADR-041-security-audit-and-containment.md、docs/HANDOFF-Day26.md、scripts/check-day26.ps1。

### Added

- `docs/architecture/ADR-015-i18n-multilingual.md`、`docs/architecture/ADR-016-app-usage-analytics.md`。
- `scripts/check.ps1` 增加「文档一致性」检查（ADR 文件存在、MODULES 含 M11、无陈旧 `M01–M10` 引用），
  条目增至 5 项；`scripts/README.md` 记录 BOM 陷阱与用法。

### Changed — 需求变更（2026-12-02 下午，需求方追加）

- **范围变更 1：多语言升级为 P0，且按「语言注册表 + 字段映射」实现**。原「国际化 = 非目标」撤销；
  V1.0 必须支持 简体中文 / English / Tiếng Việt，管理界面与生成应用均需三语。
  实现方式经需求方确认改为**数据驱动**（`m01_locales` 注册表 + `*_i18n jsonb` 字段映射），
  目的是**后续扩展其他国家语言时零代码、零迁移**——加语言 = 插一行 + 一份词典。
  决策见 `docs/architecture/ADR-015-i18n-multilingual.md`。
- **范围变更 2：新增 M11 应用使用分析与运营**。每个已发布应用要有访问人数、资源消耗、
  **可解释的潜力评分**，供判断项目是否值得继续投入。见
  `docs/architecture/ADR-016-app-usage-analytics.md`（Traefik access log 零侵入采集 →
  日聚合 → `score/grade/factors`）。
- `ARCHITECTURE.md`：ADR 表加 ADR-15/16；模块框加 M11；§3.2 加 M11 数据入口；
  §5.1 加「可翻译文本存 `*_i18n jsonb`、禁止每语言一列」「语言清单由表决定」两条约定；
  §7.1 加隐私铁律第 8 条；§9 加使用统计与运营看板；§10 演进表加语言扩展与自主运营。
- `MODULES.md`：标题改 11 模块；总览加 M11 行；M01 加 `m01_locales`（BCP-47 主键、
  `fallback_code`、`is_active`）与 `m01_platform_settings`，`teams.default_locale`，
  service 加 `list_locales/assert_locale/resolve_locale/translate`；M02 加 `locales jsonb`；
  M05/M10 改用 `*_i18n`；新增 M11 完整章节（四表、三个定时任务、七条 service 接口、五条规则）；
  禁令清单加 6 条（明文 IP / 自动下线 / 硬编码文案 / `name_en` 多列 / 分散 fallback / 写死语言清单）。
- `API_CONVENTIONS.md`：错误码加 `LOCALE_UNSUPPORTED`、`ANALYTICS_RANGE_INVALID`、
  `ANALYTICS_EXPORT_TOO_LARGE`；权限矩阵加 `analytics:read`（viewer 受限）、`analytics:export`；
  §9.1 重写为「语言注册表 + 字段映射 + `?expand=i18n` + 回退链」；头表加 `X-Locale` / `Content-Language`。
- `ROADMAP.md`：Day 1 交付物与变更说明；Day 2 加注册表种子、注册表驱动的切换器、
  字段映射约定与 `check-i18n.ps1`；Day 13 只做文件树/diff/Git 状态；
  Day 16 加 Traefik access log 前置；Day 17 加 M11 建表与采集管线；Day 20 加 analytics 权限；
  Day 21 加成本×使用交叉视图；Day 22 模板内置 i18n 与 `aif_sid`；Day 23 市场卡片显示使用量；
  **Day 24 保留「开发过程可视化」并**与运营看板**并列交付**（需求方明确：两个都要，不砍需求）；
  Day 27/28 加定时任务补算与分区清理；验收指标与风险登记各加 3 行。

### Added — Day 2（基础框架 + 三语骨架）

- **后端 i18n 注册表**：`m01_locales`（BCP-47 主键、`native_name`、`direction`、`fallback_code`、
  `is_active`、`sort_order`）与 `m01_platform_settings`（`default_locale`），迁移
  `0001_create_m01_locale_registry` 一次性建表 + 种子（`zh-CN` 默认、`en` fallback→`zh-CN`、
  `vi` fallback→`en`）。
- `m01_users` 语言服务：`list_locales / default_locale / assert_locale / resolve_locale /
  build_fallback_chain / translate`，带 60 秒进程内快照缓存与 `assert_locale` 的
  `LOCALE_UNSUPPORTED`(422)。
- `GET /api/v1/i18n/locales`：返回注册表、默认语言与分页字段（`items/default_locale/next_cursor/has_more`）。
- **Alembic 接管建表**：`backend/alembic/`（异步 env、`file_template`、不存连接串）、
  `docker-entrypoint.sh` 在容器启动时先 `alembic upgrade head` 再起 uvicorn；`requirements.txt` 加 `alembic~=1.14.0`。
- **前端三语**：`next-intl@3.26.5`、`app/[locale]/` 路由（`/` 307 → 默认语言）、
  `middleware.ts` 协商（cookie `NEXT_LOCALE` → `Accept-Language`，放过 `/api` 与 `/health`）、
  `<html lang dir>` 跟随语言、`messages/{zh-CN,en,vi}.json`（65 个 key）、
  **由注册表快照渲染的 `LocaleSwitcher`**、`/login` 登录页（错误码经 `errors.<CODE>` 本地化）。
- `frontend/lib/api.ts` 增加浏览器侧 `ApiError.code`（后端只给码，前端给文案）。
- `scripts/sync-locales.ps1`（注册表 → `config/locales.json` + `i18n/messages.generated.ts`）、
  `scripts/check-i18n.ps1`（注册表 ↔ 词典 ↔ 桥接文件 ↔ key 集合 ↔ 乱码指纹 ↔ 硬编码语言码），
  接入 `scripts/check.ps1` 第 6 步。
- `docs/screenshots/day2-{zh-CN,en}-home.png`、`day2-vi-login.png`。

### Fixed — Day 2

- JSON 响应现在显式声明 `charset=utf-8`（此前 `application/json` 不带 charset，
  Windows PowerShell 5.1 的 `Invoke-RestMethod` 按 ISO-8859-1 解码，`sync-locales.ps1`
  把「简体中文」「Tiếng Việt」写成乱码并编译进前端镜像）。`sync-locales.ps1` 改用
  `WebClient` + 显式 UTF-8 解码，`check-i18n.ps1` 增加乱码指纹校验
  （`[\u00C2-\u00F4][\u0080-\u00BF]`），避免同类问题再次静默通过。
- `frontend/Dockerfile` 改用 `npm ci` + 已提交的 `package-lock.json`（依赖可复现）。

### Added — Day 3（用户与团队）

- **M01 数据模型**：`m01_users`（email 唯一 + 格式检查、`locale` 外键到注册表）、`m01_teams`
  （slug 唯一 + 正则）、`m01_team_members`（复合主键 + `role_valid` 检查 + 反向索引）、
  `m01_refresh_tokens`（`family_id`、`token_hash` 存 sha256、`replaced_by`），迁移
  `0002_create_m01_users_teams`；`alembic check` 确认无漂移。
- **认证**：`POST /auth/register|login|refresh|logout` + `GET /auth/me`；PBKDF2-HMAC-SHA256 600k 轮、
  access JWT 15min（claims 不含 roles）、refresh 7 天一次性轮换 + **family 复用检测**；
  登录失败 10 次 / 15 分钟 → 429 + `Retry-After`（Redis 计数，故障 fail-open）。
- **团队**：`GET/POST /teams`、`GET/PATCH /teams/{id}`、成员列表/添加/改角色/移除；
  最后一名 owner 不可降级或移出，admin 只能管理 member/viewer，未注册邮箱给出 `MEMBER_NOT_REGISTERED` 提示。
- **RBAC**：`app/core/rbac.py`（8 权限 × 4 角色矩阵 + `require_permission` + `scope=summary/detail`），
  角色类型抽到 `app/core/roles.py` 解循环 import；**非成员一律 404**。
- **前端**：`lib/session.ts`（localStorage）、`lib/api.ts` 401 单飞刷新后重试一次、注册页、
  真实登录表单、`AccountMenu`（团队切换 / 内联建团队 / 退出）；三语词典扩到 **95 key**。
- `scripts/check-auth.ps1`：13 组断言覆盖注册/登录/轮换/复用检测/团队隔离/RBAC/限流；接入
  `scripts/check.ps1` 第 8 步。
- `backend/.importlinter`：3 条分层契约（core 不依赖业务模块、M01 五层、api 不得直接 import repo），
  接入自检第 7 步（Day 2 顺延项补齐）。
- `docs/architecture/ADR-017-auth-session.md`（会话与认证决策与被否方案）。
- `docs/screenshots/day3-zh-home.png`、`day3-zh-register.png`、`day3-vi-login.png`。

### Fixed — Day 3

- **refresh 复用检测之前形同虚设**：撤销 family 与 `raise` 写在同一个 `transaction()` 里，
  异常触发回滚把撤销一起抹掉（实测被复用的令牌同族仍返回 200）。改为先提交撤销、出事务再抛 401。
- `MemberRow` 从 repo 移到 `schemas/team.py`、`/auth/me` 装配下沉到 `auth_service.load_me()`，
  使 `api -/-> repo` 契约成立（否则只能写 `allow_indirect_imports` 掩盖问题）。
- 循环 import（`principal` ↔ `rbac`）导致 `ImportError: cannot import name 'Membership' from
  partially initialized module 'app.core.principal'`。

### Added — Day 4（项目管理中心）

- **M02 三表 + 迁移 `0003_create_m02_projects`**：`m02_projects`（`id, team_id, name, slug,
  description, locale, locales jsonb, status, tech_stack jsonb, git_url, created_by, deleted_at`，
  部分唯一索引 `(team_id, slug) WHERE deleted_at IS NULL`）、`m02_project_requirements`
  （`version`、`raw_text`、`prd jsonb`、`source`，只追加）、`m02_project_configs`（`key` + `value jsonb`）。
- **项目服务**（`backend/app/modules/m02_projects/`）：`active_team / list_projects / get_project /
  create_project / update_project / archive_project / delete_project / list_requirements /
  latest_requirement / append_requirement / get_configs / patch_configs / assert_project_in_team`；
  状态机（`draft→active|archived`、`active→archived`、`archived→active`）、归档后写操作 409、
  软删除用 `team:manage`、`tech_stack` 5 键白名单、slug 自动生成与冲突重试、`locales` 空回退。
- **接口**：`GET/POST /api/v1/projects`、`GET/PATCH/DELETE /api/v1/projects/{id}`、
  `GET/POST /api/v1/projects/{id}/requirements`、`GET .../requirements/latest`、
  `GET/PATCH /api/v1/projects/{id}/configs`（`null` 删键）。
- **错误码**：`TEAM_REQUIRED` 409、`PROJECT_NOT_FOUND` 404、`PROJECT_SLUG_TAKEN` 409、
  `PROJECT_ARCHIVED` 409。
- **前端项目中心**（三语）：`/[locale]/projects`（筛选 + 搜索 + 卡片）、`/projects/new`（需求、
  项目语言、产出语言多选、技术栈、Git 地址）、`/projects/[id]`（概览改名、需求版本历史与追加、
  配置行内编辑、归档/恢复、输入项目名确认删除）、`PageHeader`、`ProjectStatusBadge`、
  `lib/projects.ts`；词典新增 83 个 `projects.*` key + `common.projects`（三语共 183 key）。
- `scripts/check-project.ps1`（16 组断言）+ `scripts/check.ps1` 第 9 步；`FRONT` 检查加 `/{locale}/projects`。
- `docs/architecture/ADR-018-project-requirement-stack.md`。
- 截图：`docs/screenshots/day4-*.png`（中文列表/详情/需求版本栈/创建表单、英文创建表单、越南语列表）。

### Fixed — Day 4

- **`POST /projects` 500 `DetachedInstanceError`**：`TimestampMixin.updated_at` 用 `onupdate=func.now()`，
  UPDATE 后该列在 ORM 里过期，session 关闭后序列化 `ProjectOut` 触发回读。改为
  `default=utcnow, onupdate=utcnow`（Python 侧统一 UTC 时间源）。
- **字段校验错误变 500**：pydantic 把 `ValueError` 异常对象放进 `ctx.error`，`JSONResponse` 序列化抛
  `TypeError`。`_handle_validation` 改为只输出 `{loc, type, msg}` 的净化版本。
- **`backend/Dockerfile` 拉不到 `python:3.12-slim`**：本机镜像源 `docker.nju.edu.cn` 对 HEAD 返回
  `403 Forbidden`。改用本地已缓存的 `python:3.12-slim-bookworm`。

### Added — Day 5（开发工作区与隔离沙箱）

- **独立沙箱服务**（`sandbox/`，镜像 `aifactory/sandbox:0.1.0`）：FastAPI + `POST /exec`，
  只接 `internal` 网络、不发布端口、`X-Sandbox-Token` 鉴权（`hmac.compare_digest`）、
  容器加固（`read_only` + `tmpfs /tmp:64m` + `cap_drop ALL` + `no-new-privileges` + `mem_limit 1g` + `pids_limit 256`）。
- **命令白名单 24 个**（无 `sh/bash`，`subprocess.run(shell=False)`）；`git` 额外禁
  `push/fetch/pull/clone/remote/submodule/archive/...` 与 `-c/--config-env/--exec-path`；
  参数里的绝对路径必须在根内；stdout/stderr 各 256KB 截断、120s 超时（超时 `exit_code=124`）。
- **M06 工作区**（无新表）：`ensure_workspace`（幂等，`git init -b main` + `.gitignore` + 首个提交）、
  `list_tree / read_file / write_file / delete_file / git_status / git_log / commit / exec_command`；
  路径五道校验（`..`、绝对路径、realpath 越界、`.git/`、符号链接 `O_NOFOLLOW`）；读 1MB / 写 2MB 上限。
- **接口**：`/api/v1/projects/{id}/workspace`（POST/GET）、`/tree`、`/file`（GET/PUT/DELETE）、
  `/git/status`、`/git/log`、`/git/commit`、`/exec`；错误码
  `WORKSPACE_PATH_ESCAPE` 400 / `WORKSPACE_COMMAND_DENIED` 403 / `WORKSPACE_FILE_NOT_FOUND` 404 /
  `WORKSPACE_FILE_TOO_LARGE` 413 / `WORKSPACE_BINARY_FILE` 415 / `SANDBOX_UNAVAILABLE` 503。
- **前端**：`/[locale]/projects/[id]/workspace`（文件树含折叠与静默父路径、文件预览、Git 状态、
  提交表单、提交历史），项目详情页加「打开工作区」；词典新增 28 个 `workspace.*` key（三语 219 key）。
- `scripts/check-workspace.ps1`（25 组断言）+ `scripts/check.ps1` 扩到 10 步（五容器、三语 12 页、8 条契约）。
- `docs/architecture/ADR-019-workspace-sandbox.md`；截图 `docs/screenshots/day5-zh-workspace{,-file}.png` 等。
- `docker-compose.yml` 新增命名卷 `aif-workspaces` 与 `sandbox` 服务；`.env(.example)` 增 `SANDBOX_TOKEN`。

### Fixed — Day 5

- **沙箱重建不是自动的**：改 `sandbox/app/executor.py` 后只 `up -d backend` 会让旧容器继续跑，
  实测 `git push` 仍返回 200。守卫必须 `docker compose build sandbox && up -d sandbox` 才生效。
- 前端工作区页两个编译错误：`@/lib/time` 不存在（`formatDateTime` 在 `lib/projects.ts`）、
  `apiRequest` 的 `init` 是标准 `RequestInit`（body 需 `JSON.stringify`，库不做序列化）。
- 文件树原先平铺渲染，目录与文件同等缩进导致「`app/main.py` 看起来像在 `routers/` 下」；
  改为按 `path` 层级缩进 + 显示静默父路径前缀 + 目录可折叠。

### Added — Day 6（模型接入层）

- **M04 两张表**：`m04_providers`（`api_key_cipher` + `api_key_last4`，`models` jsonb，`uq(team_id,name)`）、
  `m04_usage_events`（每次调用一行，成功与失败都记）；迁移 `0004`。
- **密钥加密**：AES-256-GCM，根密钥由 `SECRET_KEY` 经 HKDF-SHA256（salt `aif-software-factory`，
  info `aif.field-encryption.v1`）派生；密文 `v1.<nonce>.<ct>`；接口只回 `****` + 尾 4 位。
- **OpenAI 兼容适配器**：`GET /models`、`POST /chat/completions`；上游缺 `usage` 时按 `len/4` 估算并标记；
  推理模型只返回 `reasoning_content` 时转成明确错误。
- **多地址故障转移**（`service/transport.py`）：域名解析出多个 IP 时逐个直连，TLS 仍按 hostname 校验，
  只对连接级错误换 IP；修复实测环境里「一个 IP TLS 立即 EOF 导致 100% 失败」。
- **接口**：`/api/v1/providers`（CRUD）、`/{id}/test`（200 + `ok` 表达失败）、`/{id}/chat`、`/usage`；
  错误码 `MODEL_PROVIDER_NOT_FOUND` 404 / `MODEL_PROVIDER_NAME_EXISTS` 409 /
  `MODEL_PROVIDER_DISABLED` 409 / `MODEL_PROVIDER_ERROR` 502。
- **前端** `/[locale]/settings/providers`（供应商卡片、24h 用量四项指标、测试连接、增删）；导航加「模型」；
  词典新增 31 个 `models.*` key + 4 个错误码（三语 250 key）。
- `scripts/check-models.ps1`（24 组断言，凭据读 `.secrets/providers.local.json`，脚本内无真实 Key）+
  `scripts/check.ps1` 扩到 11 步；`backend/.importlinter` 扩到 10 条契约。
- `docs/architecture/ADR-021-model-provider-access.md`；截图 `docs/screenshots/day6-*.png`。

### Fixed — Day 6

- **204 路由写返回注解会让容器启动失败**：`from __future__ import annotations` 下 `-> None` 变成字符串 `"None"`，
  FastAPI 断言「204 不得有响应体」直接抛 `AssertionError`。删掉返回注解。
- **`alembic check` 报 `updated_at` 默认值漂移**：迁移里写了 `server_default=now()` 而模型只有 Python 默认值；
  迁移改为 `nullable=True` 无 server_default，`downgrade 0003 && upgrade head` 后一致。
- **网关域名含坏 IP**：`api.a6api.vip` 有一个 IP TLS 立即 EOF，httpx 默认只取第一个地址导致全失败；
  自写故障转移传输层（ADR-021）。
- **推理模型 `max_tokens` 过小**：`glm-5.3-flash` 返回 `content=""` + `reasoning_content`；
  测试连接改用 `max_tokens=512`，并对空正文给出明确错误。
- 前端 `Phase` 联合类型漏了 `"error"` 导致 `next build` 类型错误。

### Added — Day 7（Agent 基础框架）

- **M03 三张表**：`m03_agents`（身份 + `current_version`，`uq(team_id,name)`）、
  `m03_agent_versions`（行为字段快照，`uq(agent_id,version)`，**只追加**）、
  `m03_agent_runs`（每次执行一行，含失败与 token/latency）；迁移 `0005`。
- **定义与版本分离**：只有 prompt / output_schema / temperature / max_tokens / max_steps / skills / tools
  变化才追加新版本；改名、换供应商、启停不产生版本。**运行时锁版本**，跑的过程中改 Agent 不影响本次。
- **内置四角色模板**（planner/architect/coder/tester）为只读常量，不预置数据（模板要引用团队自己的供应商与模型）。
- **结构化输出**：`output_schema` 非空时要求只输出 JSON，剥离 ``` 围栏后解析；`finish_reason=length`
  单独归因并提示调大 `max_tokens`（推理模型高频）。
- **M04 内部入口** `provider_service.complete()`（不做权限校验、失败也计量），`chat()` 复用它。
- **接口**：`/api/v1/agents`（CRUD + 启停）、`/{id}/versions`、`/{id}/run`、`/{id}/runs`、`/agents/templates`；
  错误码 `AGENT_NOT_FOUND` 404 / `AGENT_NAME_EXISTS` 409 / `AGENT_DISABLED` 409 /
  `AGENT_PROVIDER_MISSING` 409 / `AGENT_OUTPUT_INVALID` 422。
- **前端** `/[locale]/settings/agents`（列表/启停/删除、从模板创建、执行面板与最近运行）；导航加「Agents」；
  词典新增 42 个 `agents.*` key + 5 个错误码（三语 308 key）。
- `scripts/check-agents.ps1`（模板/创建/同名 409/结构化执行/版本推进/元数据不产版本/运行记录/跨团队 404/停用 409/删除）+
  `scripts/check.ps1` 扩到 12 步；`backend/.importlinter` 扩到 13 条契约（含 `m04-does-not-depend-on-m03`）。
- `docs/architecture/ADR-022-agent-definition-versioning.md`；截图 `docs/screenshots/day7-*.png`。

### Fixed — Day 7

- **`RemoteProtocolError` 变成平台 500**：供应商节点「TCP 通、TLS 建立后立刻断开」时，`httpcore` 抛的
  `RemoteProtocolError: Server disconnected without sending a response.` 既没被故障转移捕获（只认
  `ConnectError`），也没被适配器包成 `ProviderRequestError`，直接冒到 500。现在传输层把
  `NetworkError/ProtocolError/TimeoutException` 都视为该地址不可用，适配器兜底捕获 `httpcore.HTTPError`。
- **DNS 换到不可达节点**：`api.a6api.vip` 后来只解析到 `183.192.65.101`（443 丢包），可用的
  `172.80.127.126` 已不在解析结果里，换 IP 救不回来。新增供应商级可选字段 `resolve_ips`
  （迁移 `0006`）：填了就跳过 DNS 直连指定地址，SNI/证书不变，界面可填写与清除。
- **长耗时调用被前端代理掐断**：Agent 单次执行 50–70 秒，经 Next 的 `/api/v1` rewrite 代理时
  服务端日志是 `Failed to proxy … Error: socket hang up / ECONNRESET`，浏览器只拿到 **500**（后端其实成功了）。
  `next.config.mjs` 增加 `experimental.proxyTimeout = 180_000` 与 `httpAgentOptions.timeout`；
  Day 8 起执行改成异步任务，请求本身变短。
- **`finish_reason` 未初始化**：只在「正文为空」分支里赋值，却被后面的 `ChatResult(...)` 引用，
  `POST /agents/{id}/run` 稳定 500（`UnboundLocalError`）。改为解析 content 后立刻初始化。
- **截断被误报为「模型不会输出 JSON」**：`max_tokens=1500` 时输出停在半个 JSON 上；
  现在按 `finish_reason == "length"` 单独提示调大上限（自检脚本用 8000）。
- 前端 `t(\`role.${agent.role}\`)` 在严格模式下 key 是联合类型，`next build` 报 `not assignable to 'never'`，
  改为 `t(... as never) || agent.role` 兜底原值。
- `apiRequest(path, init, {auth})` 的第三个参数是选项，把 `auth: true` 写进 `init` 会被 TS 拒绝；
  `PageHeader` 是具名导出（`{ PageHeader }`），默认导入会让 `next build` 直接失败。

### Added — Day 8（多 Agent 流水线）

- **M03 两张表**：`m03_pipelines`（`status ∈ pending/running/succeeded/failed/cancelled`、
  `max_attempts` 1–5、`started_at/finished_at`、`output`）、`m03_pipeline_steps`
  （`seq` + `uq(pipeline_id,seq)`、**Agent 快照** `agent_name/role/agent_version/model`、
  `attempts`、每步 tokens/latency/输出）；迁移 `0007`。
- **后台执行**：`POST /api/v1/pipelines` 与 `/pipelines/from-template` 落库即返回 **202**，
  `asyncio.create_task` 在后台跑；前端 4 秒轮询，页面不会被分钟级请求卡住。
- **四角色链路**：按 `planner→architect→coder→tester` 取每角色第一个启用 Agent；
  缺角色 → 409 `PIPELINE_ROLE_MISSING`（`details.missing` 列出缺谁）。
- **失败重试与归因**：每步 `max_attempts` 次、退避 2s/5s/10s；失败信息形如
  「第 3 步（Pipe-coder）失败：上游返回 504」，`attempts` 在 UI 上可见。
- **取消与重启**：`POST /{id}/cancel` 在步骤边界生效；启动时 `recover()` 把
  `running/pending` 标记为 `failed(PIPELINE_INTERRUPTED)`。
- **接口**：`/api/v1/pipelines`（列表/创建/模板创建/详情/取消）；错误码
  `PIPELINE_NOT_FOUND` 404 / `PIPELINE_INVALID_STATE` 409 / `PIPELINE_ROLE_MISSING` 409 /
  `PIPELINE_INTERRUPTED` 409。
- **前端** `/[locale]/pipelines`：新建 + 最近列表 + 详情时间线（每步状态/版本/模型/tokens/耗时、
  可折叠输出、最终输出、取消按钮）；导航加「流水线」；词典新增 `pipelines.*` 23 key + 4 个错误码
  （三语 343 key）。
- `scripts/check-pipeline.ps1`（缺角色 409 / 创建即取消 202 / 四步顺序与 tokens / 终态取消 409 /
  跨团队 404 / 团队隔离）+ `scripts/check.ps1` 扩到 13 步。
- `docs/architecture/ADR-023-pipeline-orchestration.md`；截图 `docs/screenshots/day8-*-pipelines.png`。

### Fixed — Day 8

- **`get_session()` 被当成上下文管理器**：它是给 FastAPI 用的依赖生成器，`async with get_session()`
  直接 `TypeError: 'async_generator' object does not support the asynchronous context manager protocol`，
  `POST /pipelines/from-template` 稳定 500。改用 `get_session_factory()()`。
- **推理模型预算不足**：`glm-5.3-flash` 在 `max_tokens=4000` 时编码步骤仍只返回 `reasoning_content`，
  流水线失败。现在 `provider_service.complete()` 对「只有推理、没有正文」做**一次**预算翻倍重试（上限 8192），
  每次失败尝试都记一行 M04 用量，成本可见。
- **网关对长生成返回 504**：编码步骤 `max_tokens=8000` 触发上游 504。演示与文档改为
  「规划类用推理模型、编码类用更快的模型」，并在 README 写明。
- **截图脚本两个坑**：`localStorage` 写在 `about:blank` 上，导航后页面读不到会话（必须先进同源页面）；
  CDP 会先推事件，`Page.captureScreenshot` 必须读到 `id` 匹配的那条响应，否则拿到 0 字节。
- **`check-pipeline.ps1` 自检自身写错**：缺角色用例把 A 的 token 配 B 的 team → 404 噪声；
  增加「未创建成功就退出」的守卫。

### Added — Day 18（回滚 + 资源上限 + 清理，2026-12-05）

- **M08 部署回滚（迁移 0017）**：`m08_deployments.rolled_back_from` 自引用外键
  `ON DELETE SET NULL` + 索引；`POST /deployments/{id}/rollback`（`project:write`，
  跨团队 404）复用同一 target/端口，以来源镜像新建 `revision = max + 1` 的部署，
  走完整「停旧 → 起新 → 写路由」链路；目标镜像缺失 422 `DEPLOY_IMAGE_MISSING`，
  回滚到当前运行版本 422 `VALIDATION_FAILED`。
- **前端回滚入口**：部署历史每行「回滚到此版本」（当前运行版本与 pending/deploying 不显示），
  显示「回滚自 vN」，成功后跳到新部署详情；三语新增 `rollback / rollingBack /
  rollbackQueued / rolledBackFrom`。
- **应用容器资源上限**：builder 的 `docker run` 固定注入
  `--memory=23296m --memory-swap=23296m --cpus=10 --pids-limit=512`（默认按 Docker VM
  26.76 GiB / 12 vCPU 的 ~85%），可用 `DEPLOY_MEMORY_LIMIT` 等环境变量调整；
  compose 给 builder 加 2 CPU / 4 GiB `deploy.resources.limits`；sandbox 维持
  `mem_limit=1g / pids_limit=256` 的严格隔离。
- **旧版本清理**：部署成功后删除上一版容器与 `.yml/.yml.off` 路由；失败时删除半成品容器
  并尝试恢复旧容器；`stop`/`start` 现在会检查 builder 返回，容器被清理后启动返回
  404 `CONTAINER_NOT_FOUND`，有运行版本时拒绝启动旧版本。
- **每日孤儿巡检**：lifespan 启动 `deploy-patrol`（默认 86400s、延迟 300s），按
  `deployed/pending/deploying` 记录生成 keep 清单，经 builder
  `POST /maintenance/orphans` 删除孤儿容器与路由；`GET /system/disk` 超过
  `DISK_ALERT_PERCENT` 只告警，镜像不自动 prune。
- **builder 新接口**：`GET /containers/list`、`GET /images/inspect`、`GET /system/disk`、
  `POST /containers/remove`、`POST /maintenance/orphans`；请求体上限 16KB → 256KB。
- **测试与验收**：`tests/test_deploy_rollback.py`（回滚资格、容器名、缺容器识别、
  `rolled_back_from` schema）；`scripts/check-day18.ps1` 覆盖 v1→v2→回滚 v1（端口与
  Traefik 都回到 v1、v2 容器已删、`rolled_back_from` 正确）、资源 `docker inspect`
  断言、巡检 dry-run、单实例保护、跨团队与未知部署 404；`scripts/test.ps1` 共 101 passed。
- `docs/architecture/ADR-034-deploy-rollback-and-resource-limits.md`；新增环境变量
  `DEPLOY_MEMORY_LIMIT / DEPLOY_MEMORY_SWAP / DEPLOY_CPU_LIMIT / DEPLOY_PIDS_LIMIT /
  DEPLOY_CLEANUP_OLD_ENABLED / DEPLOY_PATROL_* / DISK_ALERT_PERCENT`。

### Changed — Day 18

- **模型切换完成（2026-12-07）**：门户授权 `deepseek-flash` 后，默认模型由
  `glm-5.3-flash` 改为 `deepseek-flash`；`glm` 保留为 `Loctek-GLM` 回退条目。自检脚本
  选型由 `glm*` 改为 `deepseek*`，预算回写为 planner 2000 / architect 4000 /
  coder 6000 / tester 3000；`check-agents`、`check-graph`、`check-day12`、
  `check-skills`、`check-tools` 全部实测通过。Qwen 仍未在 `/models` 暴露，未采用
  （ADR-034 §5）。

### Added — Day 20（团队权限与项目白名单，2026-12-07）

- **项目成员白名单（迁移 0019）**：`m02_project_members(project_id, user_id, role)`，
  `editor` / `viewer`；项目一旦有成员行，非 owner/admin 只能看到名单内项目，名单外 404；
  无成员行时保持全团队可见。
- **统一判权入口**：`m02_projects/service/project_access.py` 的
  `require_project_permission` 实现「团队矩阵 ∩ 项目角色」，M02/M06/M08/M11/M12 复用。
- **部署权限拆分**：`deploy:execute` 从 `project:write` 独立，部署目标/部署/回滚/启停
  都要求它；构建仍只要求 `project:write`。
- **分析两档**：viewer 只能读 scorecard（score/grade，不返回明细）；CSV 导出仅 owner/admin，
  且不含 `ip_hash` / `session_id`。
- **API**：`GET/POST /projects/{id}/members`、`PATCH/DELETE /projects/{id}/members/{user_id}`；
  `GET /projects/{id}/scorecard`、`GET /projects/{id}/usage/export`。
- **前端**：`/settings/team` 团队成员管理、`/projects/{id}/members` 项目成员管理；
  按团队角色隐藏开发/生产/部署入口；三语新增 `team` / `projectMembers` 词典。
- **验收**：`scripts/check-day20.ps1`（四账号矩阵 / 白名单 / 导出）；`scripts/test.ps1`
  119 passed；`scripts/check.ps1` 增至 24 步。

### Added — Day 24/25（开发可视化、运营看板、项目 Skill 与增量开发，2026-12-07）

- **开发过程可视化**：`m03_dev_steps` 新增 `started_at` / `finished_at`；`m03_dev_runs` 新增
  `requirement_id` / `base_commit` / `skill_snapshot` / `incremental`；`/projects/{id}/develop` 显示
  当前 stage、当前 Agent、总耗时、总 Token、每步耗时与错误。
- **运营看板**：`GET /analytics/overview`（24h/7d/30d）返回团队全部应用、PV/UV/错误率/P95/资源/成本、
  `uv_score/depth_score/quality_score/return_score` 因子分解与 A/B/C/D 建议；`/analytics/overview/export`
  导出 CSV（不含 `ip_hash` / `session_id`），仅 `analytics:export`。
- **项目 Skill**：新表 `m05_project_skills`，支持绑定、固定版本、启停、解绑；解析结果写入
  `DevRun.skill_snapshot`；跨团队 404。
- **增量开发**：`DevRunCreateIn` 新增 `requirement_id` 与 `incremental`；增量运行读取工作区文本文件
  与项目 Skill 前置到全部 Agent prompt，并记录 `base_commit`。
- 迁移 `0023_add_project_skills_and_dev_iteration.py`；新增 `scripts/check-day24.ps1`，`check.ps1` 增至 28 步。
- 文档：`docs/architecture/ADR-040-develop-visibility-and-ops-dashboard.md`、`docs/HANDOFF-Day24-25.md`。

### Added — Day 23（应用市场，2026-12-07）

- **`m10_market_apps`**：项目上架的标题/简介（多语）、`visibility(team/private)`、
  发布者、部署、查看/复制计数；`(team_id, project_id)` 唯一。
- **API**：`GET/POST /market/apps`、`GET/PATCH /market/apps/{id}`、
  `POST /market/apps/{id}/delist|relist|clone`；私有条目对非发布者返回 404。
- **M11**：`/analytics/team` 增加 `uv_prev_week` 与 `wow_pct`（上一周期 UV 为 0 时为空）。
- **前端**：`/market` 页与顶栏入口，卡片并行合并市场条目与团队分析指标；
  支持搜索、排序、上架、复制、下架/重新上架。
- **验收**：`scripts/check-day23.ps1`（上架/搜索/详情计数/复制/下架/私有可见性）；
  `scripts/test.ps1` 141 passed；`scripts/check.ps1` 增至 27 步。

### Added — Day 22（模板中心，2026-12-07）

- **三个内置模板**（`catalog.py`，代码常量）：`crud-admin` / `data-insight` /
  `internal-tool`，每个 8 个文件（`app.py`、`requirements.txt`、`README.md`、
  `farch.template.json`、`tests/test_app.py`、三语 `i18n/*.json`）。
  模板应用零第三方依赖，自带 `/healthz`、`aif_sid` cookie、`/api/beacon`。
- **团队模板（迁移 0021）**：`m10_templates`（`team_id+key` 唯一、`files` JSONB 快照、
  `name_i18n` / `description_i18n`、`skills`）；内置模板不入库，复制时保存快照。
- **接口**：`GET /templates`、`GET /templates/{key}`、
  `POST /templates/{key}/instantiate`、`POST /templates/{key}/initialize`、
  `POST /templates/{key}/copy`；读 `project:read`，写 `project:write`。
- **Skill 关联**：实例化/套用时按 slug 查 M05，命中写入项目配置 `template`，
  缺失只报告不阻断。
- **前端**：`/templates` 模板中心（卡片、详情、文件清单、创建项目、复制），顶栏入口；
  zh-CN/en/vi 新增 `templates` 段。
- **测试与自检**：`tests/test_day22_templates.py`（8 例）；`scripts/check-day22.ps1`
  实例化→构建→部署→页面/cookie/beacon→复制→套用→负例；`check.ps1` 增至 26 步。

### Added — Day 21（模型成本与可观测性，2026-12-07）

- **模型价格（迁移 0020）**：`m04_providers.models` 的每个模型增加
  `input_usd_per_1m` / `output_usd_per_1m`（美元/百万 token，0=未计价）；
  `m04_usage_events` 增加 `cost_usd NUMERIC(14,6)`、`agent_id`、`agent_name` 与
  `ck_m04_usage_cost_non_negative`、`ix_m04_usage_project_created`、`ix_m04_usage_model_created`。
- **成本快照**：`estimate_cost_usd` 在调用时按价格快照写入事件；改价不影响历史账单；
  Agent 归因用快照列、不建外键（M04 不依赖 M03）。
- **查询接口**：`GET /providers/usage?project_id=`；`GET /providers/usage/events`
  （provider/project/model/status/since_hours + limit/offset）；事件含 provider_name、
  agent、tokens、latency、error_code、cost_usd。
- **项目交叉视图**：`GET /projects/{id}/cost-view?range=24h|7d|30d`，返回
  `ai_cost_usd`、`cost_per_uv_usd`（uv=0 时 null）、`by_model`；M11 单向读 M04。
- **Prometheus**：根路径 `GET /metrics`（不在 `/api/v1`），输出 `aif_containers_live`、
  `aif_container_cpu_percent`、`aif_container_memory_mb` 与近 24h
  `aif_model_requests_total_24h` / `aif_model_tokens_total_24h` /
  `aif_model_cost_usd_total_24h{model}`；`METRICS_ENABLED=false` 时 404。
- **前端**：Provider 表单增加输入/输出单价；模型页显示 24h 成本与最近调用表；
  项目用量页增加“AI 成本 vs 使用量”卡（每 UV 成本、按模型拆分）；三语新增 25 key。
- **测试与验收**：`tests/test_day21_usage_metrics.py`（8 个用例，含价格落库与标签转义）；
  `scripts/check-day21.ps1` 用 `gpt-6-sol` 真实调用：3510 token / `$0.003531`，
  断言成本、Agent 归因、事件、项目 cost-view 与 `/metrics`；`scripts/test.ps1` 128 passed。

### Added — Day 19（端到端生产流水线，2026-12-07）
- **新增 M12 生产编排（迁移 0018）**：`m12_production_runs` / `m12_production_steps`，
  八段固定流程 `requirement → prd → tasks → develop → test → build → deploy → verify`，
  每段记录状态、输入输出、Token 与错误；同项目同时只允许一条 `pending/running`。
- **API**：`POST /projects/{id}/production-runs`（202）、列表/详情、
  `POST /production-runs/{id}/cancel|retry`；后台每段重建 Principal，跨团队 404，
  取消在段边界生效，重试复用需求与 Agent、生成新 Run。
- **前端**：`/projects/{id}/production` 一键生产页——提交需求与修复轮数、八段进度、
  历史运行、取消/重试、完成后跳构建/部署/工作区；项目详情页加入口；三语新增
  `production` 词典。
- **复用而非重写**：PRD 调 M03 Planner；开发调 M03 开发运行；测试调 M07；
  构建/部署调 M08；验证从 backend 经 Traefik 带 Host 头访问应用。
- **构建兜底**：构建前缺 `requirements.txt` 时自动补一行注释，避免模板 Dockerfile
  `COPY requirements.txt` 在最后阶段失败；部署对 `DEPLOY_IMAGE_MISSING` 做 60 秒重试。
- **测试与验收**：`tests/test_production_pipeline.py`（八段顺序、JSON 提取、任务归一、
  需求拼装）；`scripts/check-day19.ps1` 真实跑通一次无人工写代码的端到端生产，
  断言 8 段 succeeded、`app_url` 200、容器资源限制、取消/重试/跨团队 404；
  `scripts/test.ps1` 共 114 passed；`scripts/check.ps1` 增至 24 步。
- `docs/architecture/ADR-035-production-pipeline.md`、`docs/HANDOFF-Day19.md`。

### Added — Day 17（运行管理 + 使用分析，2026-12-04）



- **M09 运行中心（迁移 0015）**：`m09_container_stats`（CPU/内存/网络采样）与
  `m09_log_entries`（日志原文）；后台 30s 采样所有 `deployed` 容器，异常判据为
  未 running / 重启次数 > 0 / CPU ≥ 80% / 内存 ≥ 512MB。
- **M09 API**：`GET /projects/{id}/runtime`、`POST /runtime/sample`（202）、
  `GET /runtime/stats`、`GET /deployments/{id}/logs`、`POST /deployments/{id}/restart`；
  数据来自 builder `inspect/stats/logs/restart`。
- **M11 使用分析（迁移 0016）**：`m11_visit_events`、`m11_app_metrics_daily`、
  `m11_app_scorecards`、`m11_ingest_cursors`、`m11_project_notes`；按 inode+offset
  增量读取 Traefik `access.log`，router `@file` 后缀归一后映射到部署，IP 只存盐化哈希。
- **M11 API**：`GET /projects/{id}/usage?range=`、`GET /analytics/apps?range=`、
  `POST /analytics/ingest`（`team:manage`）；60s lifespan 任务采集 → 汇总当天 → 清理 30 天前事件。
- **前端**：`/projects/[id]/runtime`（状态/异常/采样/日志/重启）、
  `/projects/[id]/usage`（PV/UV/错误率/P95/评分/日趋势/手动采集）、
  `/analytics`（团队应用对比）；项目详情入口；三语 `runtime.*` / `usage.*` / `analytics.*`。
- **自检** `scripts/check-day17.ps1`：真实部署 → Traefik 访问（含 500）→ 运行总览 →
  采样 → 日志 → 重启 → 采集 → 使用量与团队对比 → 非法 range/成员权限/跨团队；
  已纳入 `check.ps1` 第 21 步。

### Fixed — Day 17（2026-12-04）

- Traefik `RouterName` 带 `@file` 后缀导致事件无法映射到部署、`events=0`：解析时统一去后缀。
- builder 新增 `/containers/logs|stats|restart` 后未重建镜像，日志 404、重启 503；
  重建后恢复（`docker 27-cli` 基础镜像受内网镜像源 403 影响，改用 `--pull=false` 构建）。
- `get_principal` 误从 `app.core.principal` 导入 → `ImportError`；改为 `app.api.deps`。
- `m11_ingest_cursors.source` 重复唯一约束导致 alembic 漂移；删除冗余约束（主键已唯一）。
- 验收脚本 `/missing` 返回 404 不构成 5xx：新增 `/boom` 返回 500 的路径后再断言 `errors_5xx ≥ 1`。

### Added — Day 16（应用部署，2026-12-04）

- **M08 部署中心**：`m08_deploy_targets`（项目一个目标：域名 + 14100–16100 宿主机端口 + 容器端口 + env）与
  `m08_deployments`（每次上线一条，`revision` 自增、日志与失败原因落库）；迁移 `0014`。
- **部署 API**：`GET/PUT /projects/{id}/deploy-target`、`GET /projects/{id}/deployment-plan`、
  `POST/GET /projects/{id}/deployments`、`GET /deployments/{id}`、`POST /deployments/{id}/stop|start`；
  部署异步（202 + 轮询），同项目并发 409 `DEPLOY_ACTIVE`。
- **builder 容器操作**：`/containers/run|stop|start|inspect`，固定 argv、只接受
  `aif-app-<slug>-vN` 容器名与固定宿主机端口；backend 仍不碰 docker.sock。
- **Traefik 接入**：`aif-traefik`（80，accesslog JSON 到 `aif-traefik-logs` 卷）；
  因 v3.1 Docker provider 与 Engine 29 API 不兼容，部署时由 builder 把路由写到
  `aif-traefik-dynamic` 卷（file provider 热加载），停止时置为 `.yml.off`。
- **前端部署页** `/projects/[id]/deploy`：域名/env 配置、选镜像部署、历史与日志、停止/启动、
  1.5s 轮询；项目详情页入口；三语 `deploy.*`（35 key）。
- **自检** `scripts/check-day16.ps1`：真实构建 → 部署 → 容器端口 + Traefik Host 访问 →
  停止/启动 → `revision=2` → 域名冲突/非法镜像/跨团队；已纳入 `check.ps1` 第 20 步。
- 文档：`ADR-032-app-deployment.md`、`API_CONVENTIONS` §8/§9.0.10、`MODULES` M08、
  `deploy/README.md` 与 `deploy/traefik/dynamic.yml`。

### Fixed — Day 16（2026-12-04）

- 部署服务漏 `deploy_repo` 导入导致 500（`NameError: name 'repo' is not defined`）。
- Traefik 3.1 的 Docker provider 报 `Error response from daemon:`（API 1.24 vs 1.44），
  改为 file provider，`DOCKER_API_VERSION=1.44` 保留给未来切回。
- 验收脚本用 `Invoke-WebRequest` 取到的是字节数组（PS 5.1 无 charset 时），统一改 `curl.exe`；
  `docker inspect` 的 Go 模板在 PowerShell 下被剥引号，改读 `{{json .Config.Labels}}`。
- builder 镜像首次重建命中旧层（`COPY server.py` 未生效），用 `--no-cache` 重建后确认。

### Added — Day 15（构建系统，2026-12-04）

- **独立 `builder` 侧车（`builder/server.py`）**：唯一持有 `docker.sock` 的服务，只接受
  `/workspaces` 下的构建上下文、固定 tag 规则、工作区内 Dockerfile；固定 argv、无 shell、串行构建，
  共享密钥鉴权；compose 中仅 internal 网络，backend 不挂 socket、不 import docker SDK。
- **M08 构建模块（迁移 0013）**：`m08_images` 落版本/tag/commit_sha/Dockerfile/状态/日志/
  镜像 ID/大小/耗时/错误码；`version` 项目内单调递增，`tag=aifactory/apps/<slug>:v<N>`；
  同项目并发构建 → 409 `BUILD_ACTIVE`。
- **Dockerfile 模板**：项目自带（`Dockerfile` 或 `docker/Dockerfile`）优先；否则按技术栈生成
  Python/Node/静态站点/兜底模板并写回工作区，构建可复现。
- **接口**：`GET/POST /projects/{id}/builds`、`GET /projects/{id}/builds/dockerfile`、
  `GET /builds/{id}`；后台构建，前端 `/projects/{id}/builds` 轮询展示日志与镜像信息。
- **失败收敛**：builder 不可达 → `BUILDER_UNAVAILABLE`；docker 非 0 退出 → `BUILD_FAILED`；
  后台协程异常 → `BUILD_CRASHED`；任何路径都不会停在 `building`。
- `scripts/check-day15.ps1`（第 19 步）：真实构建出 45,291,059 字节镜像（1.7 秒，命中本地层缓存）、
  版本自增 v2、跨团队/不存在 404、member 可读；后端单测 55 条、import-linter 19 条契约。

### Fixed — Day 15（2026-12-04）

- **builder 基础镜像 `docker.io` 客户端 20.10 被宿主 daemon 拒绝**（最小 API 1.44）：改用
  `docker:27-cli` + `apk add python3`。
- **`python:3.12-slim` 在 `docker.nju.edu.cn` 返回 403**：模板固定为本地已有的
  `python:3.12-slim-bookworm`、`node:22-alpine`、`nginx:1.27-alpine`。
- **`_update()` 与 repo 的 `image_id` 关键字冲突**导致构建成功后写库抛 `TypeError`、状态停在
  building：repo 参数改名 `build_id`，并加 `_run_build_safe` 兜底落 `BUILD_CRASHED`。
- `m08_release/*/__init__.py` 曾写入无引号中文导致 `SyntaxError`；`created_by` 误用
  `principal.user.id`（应为 `principal.user_id`）。

### Added — Day 12（完整 AI 开发链路，2026-12-04）

- **开发流水线服务（M03 `dev_service.py` / `dev_runner.py`）**：一次运行固定
  `planner → architect → coder → tester`；平台在沙箱里跑 `python -m unittest discover -v`，
  用**真实退出码**判定通过与否，失败则带着失败输出让 Coder 修复，最多 `max_fix_rounds` 轮。
  测试由平台执行而不是 Tester Agent「自评」，保证判定与模型无关、可复核。
- **两张表（迁移 0011）**：`m03_dev_runs`（team/project/requirement/status/stage/round/
  max_fix_rounds/agent_snapshot/output/test_exit_code/total_tokens/error，索引
  `(team_id, created_at)`、`(project_id, created_at)`）与 `m03_dev_steps`
  （run/stage/round/agent 快照/status/tokens/latency/error，索引 `run_id`）。
- **接口（前缀 `/dev-runs`）**：`POST` 202 + 后台执行、`GET` 列表（按项目过滤）、`GET /{id}`
  轮询、`POST /{id}/cancel`；同项目并发 → 409 `DEV_RUN_ACTIVE`，缺角色/缺 Coder 工具 →
  422 `DEV_AGENT_MISSING`，跨团队 404 `DEV_RUN_NOT_FOUND`。
- **按角色解析 Agent**：可显式传 `agent_ids`，否则取团队里第一个启用的同类 Agent；
  Coder 必须绑定 `read_file/write_file/list_dir`，缺工具在扣费前就拒绝。
- **前端**：`/[locale]/projects/{id}/develop` 页——需求输入、四角色选择、修复轮次、
  启动/取消、2 秒轮询、阶段时间线（含 tokens 与耗时）、测试退出码与最终摘要；
  项目详情页加入口。三语词典 `dev.*` 与 4 个错误码。
- **自检**：`scripts/check-day12.ps1` 真实跑通「客户信息管理系统（CRUD）」，断言
  `succeeded`、`test_exit_code=0`、阶段齐全、工作区里有生成的文件与测试文件；
  `check.ps1` 扩到 16 步。
- 文档：`docs/architecture/ADR-028-dev-pipeline.md`；`API_CONVENTIONS.md` §8 增 4 个错误码、
  §9.0.7 增接口与规则；`MODULES.md` 补 M03 流水线表与服务接口。

### Fixed — Day 12（2026-12-04）

- 新建运行的响应不能直接 `model_validate(run)`：flush 后未显式赋值的可空列不在
  `__dict__`（`server_default` 也没回填），`steps` 又是 `selectin` 关系，同步序列化会
  触发 `MissingGreenlet`。改为「先 COMMIT + refresh，再逐字段构造 `DevRunOut`，最后排后台任务」。
- 编辑 `.ps1` 时用 PowerShell `Get-Content`（默认按 GBK 解码）读写会破坏中文与换行；
  已改用 .NET UTF-8 读写并重新补齐 BOM。

### Added — Day 13（工作区可视化，2026-12-04）

- **Git diff 接口**：`GET /projects/{id}/workspace/git/diff?path=`，返回未提交变更的
  unified diff（`{path, diff, truncated}`，上限 200,000 字符）；`path` 为空表示整个工作区。
  未跟踪文件在 `git diff` 里是空的，接口会合成 `new file mode` + 所有 `+` 行，单文件与
  全量两种模式都覆盖。
- **工作区页面可编辑**：文件预览在只读态提供「编辑 / 查看 diff」，编辑态是等宽 `textarea`
  与「保存 / 取消」；保存走既有 `PUT /workspace/file`（路径归一、符号链接防逃逸、归档只读
  全部复用），成功后刷新目录树与 Git 状态。
- **新文件**：目录树下方输入相对路径直接新建，创建后进入编辑态；新建空文件也会显示
  「new file」合成 diff。
- **Diff 展示**：按行着色（`+` 绿、`-` 红、`@@` 青），`diffEmpty` 与 `diffTruncated`
  明确提示空 diff / 被截断；Git 状态区头部增加「查看 diff」。
- **自检**：`scripts/check-day13.ps1`——树/编辑读回/status ` M`/已提交文件 diff 含 `-v1`
  与 `+v2`/未跟踪文件 diff/全量 diff/提交后干净且 log 递增/`../etc/passwd` 400/
  跨团队 404/member 可读；`check.ps1` 扩到 17 步。
- 文档：`docs/architecture/ADR-029-workspace-visualization.md`；`API_CONVENTIONS.md`
  §9 工作区表增 `GET /git/diff`；`MODULES.md` M06 补接口说明；README 与 scripts/README 同步。

### Fixed — Day 13（2026-12-04）

- `git_diff` 在整库模式下把 `"."` 传给沙箱，被路径校验拒绝成 400
  `WORKSPACE_PATH_ESCAPE`：改为不传 pathspec（`git diff --no-color HEAD`）。
- `git_log` 的签名行与 `require_permission` 被编辑工具拼到同一行，导致
  `IndentationError` 与后端重启循环；已修复并重建镜像。

### Added — Day 14（M07 测试中心，2026-12-04）

- **测试运行服务（M07 `test_service.py`）**：`POST /projects/{id}/tests/run` 返回 202，
  后台在项目工作区执行 `python -m unittest discover -v`（沙箱白名单内，超时 120 秒），
  最多并行 2 个；状态由**真实退出码 + 计数**判定，`total == 0` 记 `error`，不让模型自评。
- **用例解析（`test_parser.py`，纯函数）**：从 unittest 的 stdout/stderr 解析每条用例的
  状态、耗时、失败消息、调用栈、文件与行号；启发式归因 `syntax/import/timeout/environment/
  assertion/runtime/unknown`；相对路径同时兼容沙箱的 `/workspaces/<team>/<project>/` 前缀。
  解析失败不影响运行记录落库，历史 `output` 可重放。
- **两张表（迁移 0012）**：`m07_test_runs`（status/command/计数/耗时/exit_code/原始 output/
  error_code，索引 `(team_id, created_at)`、`(project_id, created_at)`）与
  `m07_test_cases`（name/status/message/traceback/file_path/line_no/kind，索引 run、kind）。
  原计划的 `m07_fix_attempts` 不落地：修复由 Day 12 流水线负责，不建第二套状态机。
- **接口**：`POST /projects/{id}/tests/run`、`GET /projects/{id}/tests/runs`、
  `GET /projects/{id}/tests/summary`（通过率 + 趋势点）、`GET /tests/runs/{id}`；
  读 `project:read`、跑 `project:write`；跨团队 404。
- **前端**：`/[locale]/projects/{id}/tests` 页——运行按钮与轮询、通过率/用例统计卡片、
  趋势柱状图、运行历史、失败用例（归因徽章 + `file:line` + 消息 + 可展开堆栈）、
  已通过清单、原始输出兜底；项目详情页加入口。三语词典 `tests.*` 与项目入口文案。
- **单测**：`tests/test_test_parser.py`（通过/失败/异常/跳过、根前缀剥离、import 归因、
  0 用例、空输入、沙箱头、相对路径、summary 文案）；`tests/test_error_registry.py` 将
  `TEST_RUN_CRASHED` 归入执行级码。总测试数 29 → 41。
- **自检**：`scripts/check-day14.ps1`——真实运行 2 条通过用例 → `passed`；再写 4 条
  （2 通过 + 1 失败 + 1 异常）→ `failed`，断言归因 assertion / `tests/test_fail.py:6` /
  `1 != 2` / traceback 非空 / runtime 归因；汇总为 6 用例、4 通过、通过率 0.6667、趋势 2 点；
  历史倒序、跨团队 404、member 可读可触发。`check.ps1` 扩到 18 步。
- 文档：`docs/architecture/ADR-030-test-center.md`；`API_CONVENTIONS.md` §9.0.8；
  `MODULES.md` M07 重写；README 与 scripts/README 同步。

### Fixed — Day 14（2026-12-04）

- `start_run` 误用不存在的 `Project.is_archived` 布尔字段：项目归档是
  `status == "archived"`，改为状态判断，否则运行接口 500。
- 测试超时初值 180 秒超过沙箱 `MAX_TIMEOUT_SECONDS=120`，沙箱直接 422；
  改为 120 秒与沙箱上限对齐。
- 汇总断言按「2 条用例」写，实际失败运行包含全部 4 条（2 通过 + 1 失败 + 1 异常），
  两次运行共 6 条；修正 `check-day14.ps1` 的期望值后全绿。

### Added — Day 11（工具调用，2026-12-04）

- **工具注册表（`core/tool_runtime.py`）**：`ToolContext` / `ToolOutcome` / `ToolSpec`（OpenAI
  function schema）+ 注册、缺名校验、执行与错误映射。协议放 core，M03 与 M06 互不依赖，
  由 `app.main` 装配——守住 `.importlinter` 的 `m03-does-not-depend-on-workspace`（15 kept）。
- **7 个工作区工具（M06 `workspace_tools.py`）**：`read_file` / `write_file` / `list_dir` /
  `run_command` / `git_status` / `git_diff` / `git_commit`；路径复用 `resolve_in_workspace`，
  命令复用沙箱白名单，输出限 8000 字符，读文件限 20000 字符。
- **Agent 工具循环（M03）**：每轮把工具的 JSON Schema 传给模型，执行返回的 `tool_calls` 并
  回填 `role=tool`，直到无工具调用或达到 `max_steps`；无项目 → 422 `AGENT_PROJECT_REQUIRED`，
  未注册工具 → 422 `AGENT_TOOL_UNKNOWN`，超步数 → 422 `AGENT_STEPS_EXCEEDED`。
  参数不是 JSON 对象时以 `TOOL_ARGUMENTS_INVALID` 回给模型自纠，不判整次运行失败。
- **审计表（迁移 0010）**：`m03_agent_tool_calls`（run/team/step/tool/arguments/status/exit_code/
  duration_ms/output_preview/error_code，索引 `(run_id, step)` 与 `(team_id, created_at)`）；
  `RunOut.tool_calls` 同时返回同一份快照，列表接口不需要 N+1。
- **适配层**：`ChatResult.tool_calls` + `chat(tools=...)`；正文为空但有工具调用视为合法。
- **接口**：`GET /api/v1/agents/tools`（`project:read`）；`POST /agents/{id}/run` 支持
  `project_id`，返回 `tool_calls[]` 与 `skills[]`。
- **前端**：Agent 页工具多选（创建与绑定都可改）、运行区「运行项目」选择器、运行结果展示
  每次工具调用的 step/tool/参数/状态/耗时；三语 424 key。
- `tests/test_tool_runtime.py`（schema、排序、重复注册、未知工具、上下文透传、`AppError` 映射；
  anyio 驱动 async 用例），总测试 29 passed；`scripts/check-tools.ps1` 真实跑一次
  `write_file` + `git_status`（tokens=2527、2 次调用），`check.ps1` 扩到 15 步。
- 文档：`docs/architecture/ADR-027-agent-tool-calling.md`；`API_CONVENTIONS.md` §8 增 3 个错误码、
  §9.0.4 增工具接口与循环规则；ROADMAP Day 11 勾选并记录实测。

### Added — 工程化补强（Day 10 后，2026-12-04）

- **ADR-026 内网部署、自签证书与身份体系演进**：内网单机 + 反向代理终结 TLS；内网自建域名 +
  自签证书（推荐 mkcert 本地 CA 分发信任），不启用 HSTS；先保留邮箱自注册，飞书按
  `m01_user_identities(provider, external_id)` 映射表增量接入，不改 JWT 结构。
- **单元测试与 CI**：`tests/test_skill_parser.py`（SKILL.md 合法/非法/校验和/正文提取/BOM）、
  `tests/test_error_registry.py`（`AppError` 子类与 `API_CONVENTIONS.md §8` 的 code/HTTP 必须一致，
  源码 `code="..."` 字面量也必须登记）；`backend/requirements-dev.txt`、`pytest.ini`、
  `tests/conftest.py`；`scripts/test.ps1` 在容器内跑（22 passed）。
  `.github/workflows/ci.yml`：后端 `lint-imports` + `pytest`，前端 `npm run typecheck` + `npm run build`。
- **`scripts/backup.ps1`**：pg_dump 自定义格式 + `aif-workspaces` 卷 + `deploy/certs/`（存在才打）
  + `manifest.json`（commit/SHA256），按 `-Keep` 保留；**`scripts/reset-dev.ps1`**：默认只删
  `@example.com` 测试账号与孤儿团队，`-Full` 才 TRUNCATE 全部用户/团队（需输入 RESET）。
- **import-linter 补 M05 契约**：M05 五层 + 「M05 不依赖 M03」；`api-layer-thin` 覆盖 M03/M04/M05，
  契约数 13 → 15。同时支付历史债：`m03_agents/api/graphs.py` 直接 import `graph_repo` 违反契约，
  改为 `graph_service.list_events()`（先做团队隔离与权限校验，再读事件）。
- `.gitignore` 增加 `backups/` 与 `deploy/certs/`；README 增加测试/备份/清理命令、内网部署与
  身份演进说明；`scripts/README.md` 增加 `test.ps1` / `backup.ps1` / `reset-dev.ps1` 与 BOM、
  `docker compose cp` 权限两个坑。

### Fixed — 工程化补强（2026-12-04）

- **SKILL.md 的 `version: 1`（未加引号）被 YAML 解析成整数**，原实现报「缺少字符串字段」；
  解析器改为接受数字标量并转字符串，测试覆盖。
- **`CONFLICT` 错误码未登记**：补进 §8 作为通用 409 兜底（业务错误仍应使用具体子类码）。
- **错误码契约测试会误报执行级错误码**：`graph_runner` 的 `GRAPH_CRASHED / GRAPH_BLOCKED /
  GRAPH_NODE_FAILED / STEP_TIMEOUT / STEP_CRASHED` 是写入 `m03_task_nodes.error_code` 的运行态码，
  不是 HTTP 响应码，测试里显式排除并注释原因。

### Added — Day 10（Skill 中心）

- **SKILL.md 解析器**（`skill_parser.py`）：YAML front-matter（`key/name/version/category/description/tags/tools`）
  + 正文；校验 key 形态、semver、tags/tools 上限、单文件 64KB；`checksum=sha256(原文)`。纯函数，
  `POST /skills/validate` 直接复用。
- **迁移 0009**：`m05_skills`（团队内 slug 唯一、启停、`current_version`）+
  `m05_skill_versions`（整数版本只增、`manifest/content/checksum`、semver 与 checksum 各自唯一）。
- **接口 `/api/v1/skills`**（ADR-025）：导入（同 key 同内容 → 409）、发布新版本（semver 复用/同内容 → 409，
  key 不匹配 → 422）、列表/详情/版本历史/停用启用、只校验、注入预览（渲染后的 prompt + 字符数）。
  权限 `project:read` / `skill:write`，跨团队 404。
- **Agent 绑定 Skill**：`m03_agent_versions.skills` 改为必须指向本团队已导入的 Skill（缺失 422
  `VALIDATION_FAILED`）；执行时解析 enabled Skill、注入 system prompt（预算 16000 字符），
  run 里存快照并通过 `RunOut.skills` 返回（`slug/name/version/semver/enabled/injected/checksum`）。
  缺失 → 409 `SKILL_UNAVAILABLE`（fail-closed），停用 → 跳过但标注。
- **前端 `/[locale]/settings/skills`**：导入/校验、版本历史与原文、发布新版本、启停、注入预览；
  Agent 页新增「绑定 Skill」多选与运行结果的注入徽章。三语 415 key。
- `scripts/check-skills.ps1`：26 组断言 + 真实模型执行（输出首行 `SKILL-OK` 证明注入生效）；
  `check.ps1` 扩到 14 步。

### Fixed — Day 10

- **PowerShell 5.1 把无 BOM 的 UTF-8 脚本按 GBK 解析**：中文紧邻引号时吞掉引号，报
  `You must provide a value expression following the '/' operator`。`scripts/*.ps1` 统一改写为 UTF-8 with BOM。
- **`alembic check` 报三处漂移**：`m05_*` 模型漏了 `server_default=gen_random_uuid()`，
  `SkillVersion.created_at` 漏了 `DateTime(timezone=True)`；补齐后 `No new upgrade operations`。
- **`check-agents.ps1` 仍给 Agent 绑 `skills=@('prd')`**：Day 10 起绑定要校验存在性，改为空列表，
  绑定场景由 `check-skills.ps1` 覆盖。

### Added — Day 9（任务编排引擎：DAG）

- **通用 DAG 编排取代线性流水线**（ADR-024）：`m03_task_graphs`（图，含 `max_parallelism=1–8`、
  `step_timeout_seconds=30–3600`）、`m03_task_nodes`（节点，`node_key` + Agent 快照）、
  `m03_task_edges`（`to` 依赖 `from`）、`m03_task_events`（状态审计，只追加）。
  四角色流水线降级为「线性 DAG 模板」。
- **迁移 0008**：建四表 → 把 `m03_pipelines/m03_pipeline_steps` 的数据按 `seq` 迁成图/节点/线性边 →
  删除旧两表（实测 15 图 / 60 节点 / 45 边，token 汇总与 Day 8 记录一致）。
- **执行器 `graph_runner.py`**：依赖就绪调度（前驱全部 `succeeded` 才启动）、`max_parallelism` 限流 +
  全局并发 2、`asyncio.wait_for` 单节点超时、失败按 `max_attempts` 退避重试、暂停靠重读状态、
  取消只在节点边界、`recover()` 把中断的图标 `GRAPH_INTERRUPTED`。
- **接口 `/api/v1/graphs`**：建图（Kahn 判环）、`from-template`、详情、事件流、暂停/恢复/取消、
  单节点重试、删除；全部 202 + 轮询语义。
- **前端 `/[locale]/graphs`**：新建（输入/并行度/超时）、列表、节点时间线（依赖、tokens、耗时、折叠输出）、
  暂停/恢复/取消、失败节点重试、事件与最终输出；三语 361 key。
- `scripts/check-graph.ps1`：缺角色 409、成环 422、菱形并行（断言时间重叠）、暂停恢复、
  终态 409、跨团队 404、删除 204。

### Fixed — Day 9

- **节点失败后永远停在 `running`**：`_node_failed(final=False)` 直接 return，状态没落库；
  改为每次失败都写 `status/attempts/error_*`。
- **`server_default=utcnow`**：`TaskNode/TaskEvent.created_at` 把 Python 函数当 SQL 默认值，
  建表即报错；改为 `func.now()`。
- **迁移与外键漂移**：`alembic check` 报 `modify_default added_at`、FK 名不符命名约定；
  统一外键名、`node_id` 的 ondelete 与模型对齐、四表补 `server_default=now()`。
- **`[System.IO.File]::WriteAllText` 的相对路径按进程 CWD 解析**（不随 `cd`），
  写后端源码时报「未能找到路径的一部分」，改用绝对路径。
- **TS 文件里写了 Python 三引号 docstring**：Next 报 `Expected ';', '}' or <eof>`。
- **`next.config.mjs` 的 `httpAgentOptions.timeout`**：Next 14.2 不识别，构建告警；只保留 `proxyTimeout`。

### Added

- **仓库骨架**：按计划 §4.2 建立 `docs/ frontend/ backend/ agents/ skills/ templates/ workers/
  sandbox/ deploy/ tests/` 全套目录。
- **架构文档**：`ARCHITECTURE.md`
  - 14 条 ADR（模块化单体、PG16 单库表前缀、Redis 三用途、Celery、JWT、租户行级隔离等），
    每条含「为什么不选另一个」。
  - 后端分层规则 `api → service → repo → models` 与 5 条跨模块禁令。
  - 事务边界（只在 service 层、outbox 风格外调）、状态机、异步预算护栏。
  - 安全铁律：backend/worker 永不挂载 `docker.sock`，容器操作只经 `deploy-service` 白名单。
- **模块契约**：`MODULES.md` — M01–M10 的职责、拥有表、对外 service 接口签名、
  依赖方向与跨模块禁令清单。
- **接口规范**：`API_CONVENTIONS.md` — 命名（snake_case）、状态码矩阵、统一错误包、
  游标/offset 双分页、幂等键与乐观锁、202+Job 长任务、SSE 事件协议、
  **V1.0 全量错误码表（36 个，Day 1 当天值）**、RBAC 权限矩阵、限流基线。
- **运行骨架**：
  - `docker-compose.yml`：postgres 16 / redis 7 / backend(FastAPI) / frontend(Next.js) 四服务，
    含健康检查与 `depends_on: service_healthy` 启动顺序，网络分为 `edge` / `internal`。
  - `backend/`：FastAPI 应用工厂、pydantic-settings 配置（启动即校验）、
    `/health`（DB + Redis 连通性探活）、`/api/v1` 路由挂载、结构化日志与统一异常处理。
  - `frontend/`：Next.js 14 App Router + TypeScript + Tailwind，首页展示平台状态与服务健康。
  - `.env.example`：全部环境变量及说明，含密钥生成命令。
- `README.md`（快速开始 + 开发纪律）、`ROADMAP.md`（30 天验收标准）、`CHANGELOG.md`。
- `.gitattributes`：仓库内统一 LF（容器构建稳定），`*.ps1/*.bat` 保留 CRLF 以兼容
  Windows PowerShell 5.1。
- `scripts/check.ps1`：Day 1 一键自检（compose 配置 / 四服务 healthy / `/health` /
  前端首页），**以无 BOM 会解析失败，故文件保存为 UTF-8 with BOM**。

### Changed

- `next` 从 `14.2.18` 升到 **`14.2.35`**（npm 对 14.2.18 标记安全公告
  [2025-12-11](https://nextjs.org/blog/security-update-2025-12-11)，14.2.35 未被弃用）。
  选择继续留在 14.2 线而非升 15/16：14.2 与 React 18 组合已在 Day 1 实证可用，
  迁移风险为零；升级到 15.x（React 19）留作 Day 2 之后的独立任务评估。
- `tsconfig.json` 补 `baseUrl: "."`，让 `@/*` 别名不依赖 Next 自动改写。
- 自检脚本入口由 `./scripts/check.sh` 更正为 PowerShell 脚本；因该主机只有 Windows PowerShell 5.1
  （无 `pwsh` 7），用法统一为 `powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1`。

### Security

- 明确写入「不可信输入」边界：Agent 生成代码只在沙箱执行，LLM 返回内容视为数据而非指令。
- API Key 加密（AES-GCM）与出参脱敏要求，已写入架构与接口规范。

### Notes

- 本版本无数据库表（首个迁移在 Day 2）。数据库容器已可连接，用于验证连通性。
- 本版本 `SECRET_KEY` 仅用于占位校验，JWT 实现在 Day 3。
