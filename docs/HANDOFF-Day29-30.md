# HANDOFF — Day 29–30（V1.0.0 发布）

日期：2026-12-08
状态：✅ Day 29 干净部署验收通过；✅ Day 30 V1.0 发布交付完成。

---

## 1. 本阶段交付

| 交付物 | 路径 | 说明 |
|---|---|---|
| 部署手册 | `docs/DEPLOYMENT.md` | 干净主机安装、启动、备份/恢复、日志轮转、升级、排障、安全默认值 |
| 用户手册 | `docs/USER_GUIDE.md` | 角色权限、项目、生产、部署/回滚、分析、审计、FAQ |
| 演示案例 | `docs/DEMO.md` | 15 分钟演示线 + 话术 + 纯命令行版本 |
| 发布说明 | `docs/RELEASE_NOTES-v1.0.0.md` | 能力清单、验收证据、升级说明、已知限制 |
| OpenAPI 快照 | `docs/openapi.json` | OpenAPI 3.1，约 191KB；`scripts/export-openapi.ps1` 可重新导出 |
| 干净安装验收 | `scripts/clean-deploy-acceptance.ps1` | 独立 Compose 栈（farchclean），不碰主栈数据 |
| 业务验收 | `scripts/check-day29.ps1` | 空库注册→团队→模型→Agent→项目→八段生产→页面 200→资源限制 |
| 版本统一 | `APP_VERSION=1.0.0`、`frontend/package.json`、镜像 tag | 平台自身版本；应用级 Release 仍按决策推迟 |

---

## 2. Day 29 实测证据

隔离栈（独立容器名前缀 `farchclean-`、独立卷/网络、端口 8088/18000/13000、应用端口 9200–9299）：

- 7 个服务全部 healthy，空库启动自动迁移到 head。
- `check-day29.ps1` 结果：`project=day29-136d`、八段 succeeded、`elapsed=118s`、`tokens=157419`、
  `app_url` 页面 200 且含 `Hello Day29`、容器 mem=24427626496 / cpu=10000000000 / pids=512 / cap-drop ALL。
- 清理：`docker compose -p farchclean down -v` 后无残留容器/卷/网络，主栈 7 容器保持运行。

> 第一次验收的两个误报已修：健康字段应为 `checks.database`；`GET /teams` 返回数组而不是 `{items}`。

---

## 3. Day 30 发布检查

- 全量 `scripts/check.ps1` 31 步通过（含 Day19 e2e、Day28 压测、Day27 恢复）。
- `scripts/test.ps1` 182 passed。
- `lint-imports` 23 kept / 0 broken；`alembic check` 无漂移（head `0025`）。
- i18n 864 keys（zh-CN/en/vi 一致）。
- 版本：`/health` 返回 `version: 1.0.0`；镜像 `aifactory/{backend,frontend,builder,sandbox}:1.0.0`。
- 仓库 tag：`v1.0.0`。

---

## 4. 已知限制（延续）

1. 单机 Compose，无多副本/高可用；多实例需拆分迁移 job 与共享存储。
2. 用户应用无独立 Release/Channel/Git tag（决策推迟到 V1.0 之后）；平台 tag 仅用于平台发版。
3. 生产取消只在阶段边界生效；重试整条重跑。
4. 无 SSE，前端轮询；长任务耗时受模型速度影响。
5. 成员/审计列表未分页；scorecard 未计算时返回空字段。
6. 干净安装验收面向本机 Docker Desktop；真实主机按部署手册执行。

---

## 5. 下一步（V1.0 之后）

- 应用级 Release / Channel / Git tag（补齐版本管理右半边）。
- SSE/WebSocket 实时进度，替代轮询。
- 多实例与独立迁移 job、对象存储隔离工作区。
- 更细的 API Key scope 与配额。
- 告警接入（Prometheus Alertmanager / 邮件 / IM）。
