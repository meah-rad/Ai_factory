# ADR-026 内网部署、自签证书与身份体系演进

- 状态：已接受（2026-12-04）
- 关联：ADR-019（安全沙箱）、ADR-025（Skill 中心）、`docs/runbooks/`（待补）
- 决策者：项目负责人（D4、D5）

## 背景

平台定位是团队内部使用的 AI 软件工厂，不面向公网。当前实现是单机 Docker Compose：
前端 3000、后端 8000、Postgres 5432、Redis 6379，全部只监听本机 / 内网。
需要回答两个问题：

1. 内网里怎么让浏览器「安全上下文」成立（`crypto.subtle`、剪贴板、Service Worker 都要求
   HTTPS 或 localhost）；没有公网域名，证书从哪来。
2. 登录方式。当前是邮箱 + 密码自注册；后续要接入飞书账户体系（D5），如何在不推翻现有
   `m01_users` / JWT 体系的前提下预留。

## 决策

### 1. 部署形态：内网单机 + 反向代理终结 TLS

- 服务仍然只跑在一台内网主机上；对用户暴露的只有一个入口（`deploy/` 下的 traefik 或
  等价的反向代理），HTTP 80 只做 301 跳 HTTPS，业务端口不直接暴露到内网。
- 入口域名使用内网自建域名（例如 `aifactory.<内网域名>`），通过内网 DNS 或各机器
  `hosts` 解析到主机 IP。域名只写进 `.env` 的 `PUBLIC_ORIGIN`，代码不硬编码。
- 证书：默认自签。推荐用 `mkcert` 生成一套本地 CA + 服务器证书，把 CA 根证书分发给
  团队成员安装一次，浏览器即不再告警；没有 mkcert 时用 `openssl` 生成自签证书，
  代价是每台机器要手动信任。证书与私钥放 `deploy/certs/`，**不入库**（`.gitignore`）。
- 自签证书没有公共 OCSP/CRL，内网也不该依赖外网吊销检查，因此：
  - 不启用 HSTS（避免以后换正式证书时被锁死）；
  - 不启用 OCSP stapling；
  - `Secure` / `HttpOnly` / `SameSite=Lax` 的 Cookie 与 refresh token 策略保持不变
    （HTTPS 下 `Secure` 才生效，这也是必须上 TLS 的原因之一）。
- 备份：证书与私钥要和数据库一起备份（见 `scripts/backup.ps1` 的说明），
  否则恢复后所有客户端都要重新信任。

### 2. 身份体系：先自注册，飞书作为「身份提供方」增量接入

- 当前保留邮箱 + 密码自注册（`POST /auth/register`），团队由创建者成为 owner。
- 接入飞书时**不改 `m01_users` 的主键与 JWT 结构**，新增一张身份映射表：

  ```
  m01_user_identities(id, user_id FK m01_users, provider text, external_id text,
                      union_id text, created_at, last_login_at,
                      UNIQUE(provider, external_id))
  ```

  飞书扫码 / OAuth 回调拿到 `open_id`，先按 `(provider='feishu', external_id)` 查映射；
  命中则签发本平台 JWT；未命中时按企业邮箱匹配已有用户并写映射，仍无则创建新用户
  （可配置为「仅允许企业域名邮箱」）。平台自己的密码登录继续可用，作为兜底。
- 不在本 ADR 里落地飞书 SDK：它要求企业自建应用、回调域名与密钥托管，
  属于企业集成阶段（Day 21+）的工作。本 ADR 只锁定「映射表 + 身份提供方」这个形状，
  避免未来把 `open_id` 直接塞进 `m01_users` 造成一个用户多身份无法表达。
- 飞书之外的第二身份提供方（如钉钉、企业微信）按同一张表扩展，`provider` 区分。

## 被否方案

| 方案 | 否决原因 |
|---|---|
| 内网直接用 HTTP + localhost 例外 | 其他机器访问不是安全上下文，`crypto.subtle` 与部分 API 不可用；Cookie `Secure` 失效 |
| 申请公网域名 + Let's Encrypt | 内网主机无法完成 HTTP-01；DNS-01 需要公网 DNS 权限，且暴露面变大 |
| 每个服务各自配证书 | 证书轮换要改多处；反向代理统一终结更简单，也便于加访问日志 |
| 把飞书 `open_id` 加到 `m01_users` 列 | 一个用户可能有多个身份提供方；换企业后 open_id 变化会污染用户表 |
| 直接信任飞书 JWT 不落地用户 | 团队、项目、审计都挂在本地 `user_id` 上，必须落映射 |

## 后果

- 新增部署文档与证书生成脚本（`deploy/certs/`、README「内网部署」节），
  `PUBLIC_ORIGIN` 参与 CORS 与 Cookie 配置的校验。
- `scripts/backup.ps1` 需要把 `deploy/certs/` 一并纳入备份清单。
- 安全评审时要确认：入口只暴露 443；80 仅跳转；业务端口绑定 `127.0.0.1` 或内网网卡。
- 飞书接入时新增 `m01_user_identities` 迁移与 `POST /auth/feishu/callback`，
  现有登录接口不变，前端登录页加「飞书登录」入口即可。
