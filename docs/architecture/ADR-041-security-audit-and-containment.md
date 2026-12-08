# ADR-041：审计日志、路径逃逸与容器隔离红线

- 状态：已采纳（Day 26）
- 日期：2026-12-08
- 相关：ADR-005（builder 沙箱）、ADR-007（失败边界）、ADR-025（运行时采样）、ADR-040（运营看板）

## 背景

Day26 要求把“安全加固”落到可验证的代码与红线，而不是只写在文档里。当前系统有三个暴露面需要收口：

1. 变更类 API（建项目、部署、回滚、发布、重试等）没有统一留痕，出事无法回溯“谁在何时改了什么”。
2. 工作区文件 API 虽然做了 `..`、绝对路径、`.git`、符号链接校验，但在 Windows 主机上 `C:\...` 仍可能被误判为相对路径。
3. 应用容器虽然做了资源限制，但没有默认丢弃 Linux capabilities，也没有禁止提权；沙箱容器需要明确“无 Docker Socket、rootfs 只读、cap-drop ALL”。

## 决策

### 1. 审计日志用“中间件 + 登录显式记录”

- 新增 `m01_audit_logs`（`backend/app/modules/m01_users/models/audit.py`），字段：`team_id`、`user_id`、`user_email` 快照、`action`、`method`、`path`、`status_code`、`ip`、`detail`、`created_at`。
- 中间件 `_audit_mutations` 对所有 `POST/PUT/PATCH/DELETE` 请求在响应后写一条记录；`/auth/login` 跳过，由登录路由显式记录成功/失败（失败没有团队归属，`team_id` 为空）。
- `action` 用路径模板归一（如 `/projects/{id}/deployments` → `deploy.create`），未知变更回退到 `http.<method>`；`detail` 只放非敏感字段，不记录请求体、密码、API Key。
- 查询接口 `GET /audit-logs` 仅 `team:manage`，按团队隔离；`since_hours` 默认 168，`limit` 默认 100。

理由：业务代码不需要在每个写接口手写审计；中间件能保证“新增接口默认被审计”，登录这种特殊动作再显式补。写入失败只告警不阻断业务，避免审计成为可用性单点。

### 2. 文件路径拒绝 Windows 盘符

`workspace_service.normalize_relative` 在原有校验前增加：长度 ≥2 且第二个字符为 `:` 直接抛 `WorkspacePathEscape`（400）。这样 `C:\Windows\win.ini` 与 `..\escape.txt` 一样在进入文件系统前被拒。

### 3. 应用容器默认 cap-drop ALL + no-new-privileges

`builder/server.py` 的 `docker run` 参数追加：

```
--cap-drop ALL --security-opt no-new-privileges:true
```

与 Day18 的资源限制一起由 builder 统一注入，业务/部署层无法绕过。应用容器因此不能 `setuid`、不能拿回被丢弃的 capability；需要特权的应用不在本平台支持范围。

### 4. 沙箱红线

沙箱容器保持：不挂载 `/var/run/docker.sock`、`cap_drop: ALL`、`read_only: true`、`no-new-privileges`。`check-day26.ps1` 用 `docker inspect` 断言这三项，避免后续 compose 改动回退。

## 后果

- 所有写操作有审计记录；团队 owner/admin 可在 `/settings/audit` 查看，viewer/member 不可读。
- 审计表会随写操作增长，当前不做自动归档；Day30 前如数据量明显，再加按天分区或清理任务。
- 生成的应用若需要额外 capability（如绑定低端口），需要平台显式放开；当前默认不支持。
- `no-new-privileges` 会让镜像内 `sudo`/setuid 二进制失效，这是预期行为。

## 验证

- `scripts/check-day26.ps1`：注册/登录/建项目后审计含 `project.create` 与 `auth.login`；viewer 读审计 403；`../escape.txt` 与 `C:\Windows\win.ini` 均 400；沙箱与应用容器 `CapDrop=ALL`、应用 `no-new-privileges`。
- `tests/test_day26_security.py`：动作归一、合法路径、5 种逃逸路径。
- `scripts/test.ps1` 166 passed；全量 `scripts/check.ps1` 29 步。
