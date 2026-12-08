# docs/ — 详细设计与交付文档

这里是**展开的细节**。根目录的 `ARCHITECTURE.md` / `MODULES.md` / `API_CONVENTIONS.md`
是冻结的契约，本目录存放按主题展开的设计与手册。

| 目录 | 内容 | 何时填充 |
|---|---|---|
| `requirements/` | 需求池、P0/P1/P2 明细、验收用例（案例 A/B/C） | Day 4 起持续 |
| `architecture/` | ADR 全文（`ADR-NNN-*.md`）、时序图、状态机图 | 每次架构变更 |
| `database/` | ER 图、表结构说明、索引与迁移说明 | Day 3 起随表增长 |
| `api/` | OpenAPI 导出快照、鉴权流程说明、SSE 协议细节 | Day 3 起 |
| `security/` | 威胁模型、密钥管理、沙箱隔离说明、审计清单 | Day 26 汇总 |
| `deployment/` | 部署手册、运维手册、故障处理（Runbook） | Day 29–30 |

V1.0 的实际手册放在本目录根下（不另建子目录，避免空壳）：

| 文件 | 内容 |
|---|---|
| `DEPLOYMENT.md` | 干净主机安装、启动、备份/恢复、日志轮转、升级、排障 |
| `USER_GUIDE.md` | 角色权限、项目/生产/部署/分析/审计/FAQ |
| `DEMO.md` | 15 分钟演示脚本与话术 |
| `RELEASE_NOTES-v1.0.0.md` | V1.0 能力、验收证据、已知限制 |
| `openapi.json` | 运行中 API 的 OpenAPI 3.1 导出快照 |

## 阅读顺序建议

新加入的人（或新的 AI 会话）按这个顺序读，20 分钟能上手：

1. 根 `README.md` → 知道这是什么、怎么跑
2. 根 `ARCHITECTURE.md` §1–§4 → 知道分层与禁令
3. 根 `MODULES.md` → 知道要改的东西归谁
4. 根 `API_CONVENTIONS.md` → 知道接口怎么写
5. 本目录按需深入
