# CHANGELOG

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.1.0] - 2026-12-02 — Day 1：项目初始化与架构冻结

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
  **V1.0 全量错误码表（37 个）**、RBAC 权限矩阵、限流基线。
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
- 自检脚本入口由 `./scripts/check.sh` 更正为 `pwsh -File ./scripts/check.ps1`。

### Security

- 明确写入「不可信输入」边界：Agent 生成代码只在沙箱执行，LLM 返回内容视为数据而非指令。
- API Key 加密（AES-GCM）与出参脱敏要求，已写入架构与接口规范。

### Notes

- 本版本无数据库表（首个迁移在 Day 2）。数据库容器已可连接，用于验证连通性。
- 本版本 `SECRET_KEY` 仅用于占位校验，JWT 实现在 Day 3。
