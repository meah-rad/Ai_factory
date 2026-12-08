# Day 26 交接：安全加固

日期：2026-12-08
状态：代码与自检已完成，全量 29 步通过，待提交推送。

## 交付

| 项 | 结果 |
|---|---|
| 审计日志 | 新表 `m01_audit_logs`，变更请求中间件自动记录，登录显式记录；`GET /audit-logs`（team:manage，团队隔离） |
| 审计前端 | `/settings/audit`：动作过滤、1h/7d/30d/1y、时间/操作者/动作/请求/状态码/IP |
| 文件访问 | 拒绝 `..`、绝对路径、`.git`、NUL、符号链接逃逸，新增 Windows 盘符拒绝（400 `WORKSPACE_PATH_ESCAPE`） |
| 容器隔离 | 应用容器由 builder 注入 `--cap-drop ALL --security-opt no-new-privileges:true` |
| 沙箱红线 | 无 docker.sock、`cap_drop: ALL`、rootfs 只读；由 check-day26 断言 |
| 迁移 | `0024_add_audit_logs.py`，current=0024 |
| 测试 | `scripts/test.ps1` 166 passed（新增 `tests/test_day26_security.py`） |
| 自检 | `scripts/check-day26.ps1` 通过；全量 `scripts/check.ps1` 29 步通过（Day19 e2e 106s/60522 tokens，Day26 审计/路径/容器隔离全部 OK） |

## 关键实现

- `backend/app/api/deps.py` 把 Principal 挂到 `request.state.principal`，中间件复用，避免重复解析 token。
- `backend/app/main.py` 的 `_audit_mutations` 只处理变更方法；`/auth/login` 排除；审计写入异常只 `logger.warning`。
- `audit_service.classify` 集中维护 action 名称；新增写接口时优先在这里加映射。
- `workspace_service.normalize_relative` 的盘符判断放在 `PurePosixPath` 之前。
- `builder/server.py` 的 docker run 顺序：`--network` → 资源限制 → `--cap-drop ALL` → `--security-opt no-new-privileges:true` → env/labels → image。

## 已知问题

1. 登录失败审计的 `team_id` 为空，团队管理员看不到，只有平台级查询可见；当前没有平台管理员角色。
2. 审计只在响应后写，若进程在响应与写入之间崩溃会丢一条；对安全审计可接受，对账务不可接受（账务走 usage_events）。
3. `detail` 目前只存极少量字段；后续要记“改了哪些字段”需要各服务提供 diff。
4. 生成应用若确实需要额外 capability，当前无放行机制。
5. 审计表无归档/分区，长期会膨胀。
6. `check-tools.ps1` 允许模型尝试白名单外命令（如 `od`），被拒（`WORKSPACE_COMMAND_DENIED`）视为安全边界生效，只要求至少一次 `run_command` 成功；避免模型选词波动导致误报。

## Day 27 建议

进入可观测性与告警（ROADMAP Day27）：请求指标、错误率、慢查询、容器异常重启、LLM 失败率；把 Prometheus `/metrics` 接到规则与通知。
