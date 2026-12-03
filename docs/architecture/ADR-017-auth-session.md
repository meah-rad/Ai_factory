# ADR-017 会话与认证：JWT 双令牌 + refresh 轮换 + 团队隔离落在仓储层

- **状态**：已接受（Day 3）
- **日期**：2026-12-03
- **影响模块**：M01（owner）、M02–M11（通过 `Principal` 消费）
- **相关**：`API_CONVENTIONS.md` §9 / §9.0，`MODULES.md` M01

---

## 1. 问题

平台要同时满足三件事：

1. **服务端无状态**：API 水平扩容时不能靠「存在进程内存里的 session」；
2. **令牌可撤销**：用户退出、密码泄露、设备丢失时，必须能立刻让某个会话失效；
3. **团队隔离不可绕过**：任何模块写查询都不能「忘记加 `team_id`」，否则一次疏漏就是跨租户数据泄漏。

前端的第一个版本还要能跑在 Docker 里、无额外组件（不引 OAuth 服务器、不引 Redis session store 之外的依赖）。

## 2. 决策

### 2.1 双令牌（access + refresh），都是 JWT

| 项 | 取值 | 理由 |
|---|---|---|
| access token | HS256 JWT，15 分钟 | 短到泄露的影响窗口有限，长到不必每页刷新 |
| refresh token | 随机 48 字节（`secrets.token_urlsafe(48)`），**不是 JWT** | 它只存库、只做一次比对；做成 JWT 只会让「撤销」变复杂 |
| 存储 | `m01_refresh_tokens`：`token_hash`（sha256）、`family_id`、`expires_at`、`revoked_at`、`replaced_by` | 明文令牌不落库，泄漏数据库也拿不到可用令牌 |
| 有效期 | access 15 min / refresh 7 天（`ACCESS_TOKEN_TTL_MINUTES`/`REFRESH_TOKEN_TTL_DAYS`） | 与 §9 约定一致 |

access token 的 claims 只有 `{sub, typ:"access", iat, exp, jti}`。**不把 roles / team_ids 放进令牌**：
角色随时可能被改（降级、移出团队），令牌里带旧权限就等于给了 15 分钟的越权窗口；
`/auth/me` 与 `deps.get_principal()` 每次从库里读成员关系。

### 2.2 refresh 轮换 + family 复用检测

- 每次 `POST /auth/refresh`：签发新 refresh → 旧的 `revoked_at=now, replaced_by=新id`；新旧同 `family_id`。
- 已撤销的 refresh 再次出现 = **令牌被复制使用**（legit 客户端不会重放旧令牌）：
  立即撤销**整条 family**，返回 401 `AUTH_REFRESH_REVOKED`。攻击者与受害者一起掉线，用户重新登录即可。

实现细节（踩过的坑）：撤销必须在**独立已提交的事务**里完成，再抛 401。
最初把 `raise` 写在 `transaction()` 内，异常触发回滚，family 撤销被一起抹掉 —— 冒烟测试里
「复用后同 family 的新令牌仍返回 200」才暴露出来。现在用 `reused` 标志：事务内撤销并提交，出事务后抛错。

### 2.3 密码存储

PBKDF2-HMAC-SHA256，600,000 轮，格式 `pbkdf2_sha256$<轮数>$<盐>$<摘要>`（base64url）。
选 PBKDF2 而不是 argon2id：`hashlib` 标准库自带，镜像不必装编译依赖；
`verify_password` 里留了 `password_needs_rehash()`，将来换算法可以登录时渐进升级。

登录时对不存在的邮箱也跑一次**假哈希校验**（`_DUMMY_HASH`），避免用响应时间枚举已注册邮箱。

### 2.4 登录限流：Redis 计数，故障时 fail-open

key = `auth:fail:<sha256(email|ip)[:32]>`，15 分钟窗口内失败 10 次 → 429 + `Retry-After`。
Redis 不可用时**放行**并记 warning：登录是可用性关键路径，把所有人锁在门外比多几次暴力尝试更糟。
（暴力破解的兜底还有 PBKDF2 600k 轮的成本 + Day 26 的网关限流。）

### 2.5 RBAC 收口在 `app/core/rbac.py`

- 8 个权限、4 个角色、一张 `PERMISSION_MATRIX` 表，`can(role, permission, scope=...)` 单点判定。
- `require_permission()` 返回 `Membership`；**非成员一律 404**（`NotFound`），成员但权限不足才 403。
  这是有意的：403 会告诉攻击者「这个团队存在」。
- `analytics:read` 对 viewer 是受限读（`scope="summary"`），矩阵里用 `_SUMMARY_ONLY` 表达。

角色类型单独放在 `app/core/roles.py`，因为 `principal` 与 `rbac` 互相引用会触发
`ImportError: cannot import name 'Membership' from partially initialized module 'app.core.principal'`
（循环 import）。纯类型下沉是最小解法。

### 2.6 团队隔离落在仓储层

`team_repo` 的每个函数签名都带 `team_id`，service 只能通过 `principal.membership(team_id)` 拿到它。
路由里绝不出现 `where(Team.id == ...)`。`backend/.importlinter` 的三条契约（core 不依赖业务模块、
M01 分层 api→service→repo→schemas→models、api 不得直接 import repo）把这个约定变成 CI 会拦的规则。

### 2.7 前端会话存储：localStorage（有代价，Day 26 换）

令牌存在 `localStorage`（`aif.session`），`X-Team-Id` 存在 `aif.team_id`。
- 优点：实现最短，刷新页面不掉登录，Docker 内无 cookie 域问题。
- 代价：**任何 XSS 都能读走令牌**。因此前端禁止 `dangerouslySetInnerHTML`，且 Day 26 安全加固会把
  令牌改为 httpOnly + SameSite=Lax cookie（需同时加 CSRF 双提交令牌）。
- `apiRequest()` 在 401 时用 refresh 换新令牌并**只重试一次**；并发 401 共享同一个刷新 Promise，
  避免一串请求把 refresh 轮换链打断（每次轮换旧令牌即失效）。

## 3. 被否的方案

| 方案 | 否决理由 |
|---|---|
| 服务端 session + Redis | 引入会话存储运维成本，且前端跨域/容器内 cookie 配置更麻烦；V1.0 无此必要 |
| 只发一个长期 JWT（无 refresh） | 无法撤销；泄露后 7 天内都有效 |
| access token 里塞 roles | 角色变更后存在最长 15 分钟的越权窗口 |
| 在路由里显式写 `team_id` 过滤 | 靠自觉；漏一处就是跨租户泄漏，且 code review 难以全覆盖 |
| refresh 复用只记日志不撤销 | 检测到了却不处置等于没检测 |

## 4. 遗留与后续

- **Day 26**：cookie 化 + CSRF、令牌绑定设备指纹（可选）、密码修改后撤销全部 family。
- **Day 26**：`/auth/login` 增加图形验证码或指数退避（当前只有固定窗口计数）。
- **Day 20**：团队邀请改为「邀请链接 + 一次性 token」，替代当前的「邮箱必须已注册」限制。
- 未做：2FA、SSO、审计日志（Day 26 的审计项）。
