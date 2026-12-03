# ADR-021：模型接入层（多 Provider、密钥加密、多地址故障转移）

- **状态**：已接受（Day 6，2026-12-03）
- **决策者**：架构（人工） + AI 实现
- **相关**：ADR-006（Provider Adapter 抽象）、ADR-013（安全基线）、ADR-020（镜像来源）

## 1. 问题

M03 的 Agent 需要一个统一的「模型调用」入口，且必须满足：

1. **可插拔**：至少两家供应商（本次是两个 OpenAI 兼容网关），切换供应商不改 Agent 代码。
2. **密钥安全**：API Key 不能明文入库、不能进日志、不能出现在任何接口响应里。
3. **可计量**：每次调用记录 prompt / completion / total tokens 与延迟，Day 21 做成本管理要用。
4. **可用性**：真实世界里「域名解析出多个 IP、其中一个是坏的」是常见故障，不能让一次调用随机失败。

## 2. 决策

### 2.1 只做「OpenAI 兼容」一种适配器

`kind` 预留在表里（`m04_providers.kind`），V1.0 只实现 `openai_compatible`：
`GET {base_url}/models`、`POST {base_url}/chat/completions`。

理由：本次两家供应商都是 OpenAI 兼容协议；几乎所有国内网关、vLLM、Ollama、OpenRouter 也都兼容它。再抽象出「Anthropic Messages API」这类私有协议，收益在 V1.0 不成立 —— 等真出现需求再加 `kind` 分支，接口层不变。

**被否**：
- 引入 LangChain / LiteLLM：一层依赖换来的主要是「更多格式适配」，而我们需要的是「可审计的调用 + 计量」，自己写 200 行更可控；
- 每个供应商一个子类：协议相同时纯属重复代码；
- 用 SDK（openai-python）：它内部固定 httpx 客户端，无法接入下面的多地址故障转移。

### 2.2 密钥用 AES-256-GCM 加密，根密钥由 HKDF 派生

```
SECRET_KEY --HKDF-SHA256(salt="aif-software-factory", info="aif.field-encryption.v1")--> 32B key
plaintext  --AES-256-GCM(random 12B nonce)--> "v1.<b64url(nonce)>.<b64url(ciphertext+tag)>"
```

- **为什么不直接拿 SECRET_KEY 当 AES 密钥**：JWT 签名与字段加密共用一个原始密钥，一旦其中一处泄漏（例如某天把 JWT 密钥打进日志），两处同时失守。HKDF 让两者成为独立子密钥，且将来轮换只需要加 `info` 版本。
- **为什么密文带 `v1.` 前缀**：轮换算法时能按版本解密，不必停机。
- 库里额外存 `api_key_last4`，接口只回 `****UHcy` 这种形式，用户能确认「填的是不是那一把」，但拿不到明文。
- 明文密钥只存在于：请求体（内存）、解密后的 `OpenAICompatibleClient` 实例（单次调用生命周期）。**不写日志、不写异常消息**（`ProviderRequestError` 只带上游状态码与上游错误消息）。

### 2.3 多地址故障转移的传输层

`https://api.a6api.vip/v1` 解析出 `182.16.62.234`（TLS 立即 EOF）与 `172.80.127.126`（正常）。httpx 默认按 `getaddrinfo` 顺序取第一个，于是 100% 失败。

自写 `AddressFailoverTransport`（`backend/app/modules/m04_models/service/transport.py`）：

- 用 `anyio.getaddrinfo` 拿全部地址（进程内缓存 60s）；
- 逐个 IP 用 `httpcore.AsyncConnectionPool` + `_PinnedBackend` 直连；
- **TLS 仍按原 hostname 做 SNI 与证书校验**（只替换 TCP 目标，不改 TLS 身份）；
- 仅对链路级异常换下一个地址：`NetworkError`（含 `ConnectError`/`ReadError`/`WriteError`）、`ProtocolError`（含 `RemoteProtocolError` —— TLS 握手后对端直接断开，正是坏节点的典型表现）、`TimeoutException`；HTTP 层错误照常返回（4xx 是业务错误，不该换 IP 重试）；
- 手工补 `Host` 头 —— `httpcore` 直连时不会自动加，会报 `Missing mandatory Host: header`。

**补充（Day 7 实测修正）**：只捕获 `ConnectError`/`ConnectTimeout` 是不够的。坏节点表现为「TCP 能连、TLS 建立后立刻断开」，抛的是 `httpcore.RemoteProtocolError: Server disconnected without sending a response.`；而且它没有被 httpx 包装，直接冒成平台 500。修法两层：

1. 传输层把 `ProtocolError` 也当作该地址不可用，继续试下一个 IP；
2. 适配器兜底捕获 `httpcore.HTTPError` → `ProviderRequestError`，**任何链路异常都不允许变成 500**（平台 5xx 只能表示平台自身故障）。

**还有一个 DNS 每天都在变的情况**：`api.a6api.vip` 后来只解析到 `183.192.65.101`（443 直接被丢包），可用的 `172.80.127.126` 已不在解析结果里 —— 换 IP 也救不回来。

**最终根因（用户指出）**：写错了主机名。该网关的 `api.` 子域是个不稳定的旧入口，正确入口是 **`https://a6api.vip/v1`**（apex 域名解析出 4 个 IP，均可用，实测 `/models` 200、`pong` 正常）。所以第一优先是「确认主机名对不对」，而不是立刻上固定 IP。

固定 IP 仍然保留为兜底能力：供应商级可选字段 `resolve_ips`（逗号分隔的 IP），填了就完全跳过 DNS、只连这些地址，SNI 与证书校验仍用原域名。语义等价于给这个域名写一条 hosts 记录，但**存在数据库里、按团队配置、可随时清除**，比改宿主机 hosts 可审计得多。

- 界面入口：模型供应商页「固定 IP（可选）」，卡片上以琥珀色标注「固定 IP：x.x.x.x」，提醒运维「这里写死了一个地址」；
- 校验：非法 IP 直接 422，不静默丢弃；
- 清除：提交空串即回到系统 DNS。

**被否**：
- 在宿主机 hosts 里写死好 IP：运维脆弱、换 IP 就崩、重建环境就丢（「放进供应商配置、可选、可清除」的 `resolve_ips` 才是接受的形态）；
- **强制**用户填 IP：默认仍走 DNS + 自动故障转移，`resolve_ips` 只在自动切换救不回来时才用；
- 失败重试整条请求 3 次：坏 IP 仍在列表首位，重试仍全失败（实测如此）；
- 换用 aiohttp + 自己写 TLS：证书校验要自己实现，风险更高。

代价：只支持 HTTP/1.1、每次调用新建连接（不复用），失去 HTTP/2 与连接池收益。模型调用是秒级、低频操作，这个代价可以接受；流式输出与连接复用留到 M03 需要时再评估。

### 2.4 计量以上游 `usage` 为准，缺省才估算

`usage.prompt_tokens` 与本地字数永远对不上（实测 18 个字的提示被上游计成 3468 token —— 网关自身会注入系统提示或工具定义）。所以：

- 上游返回 `usage` 就原样入库，`usage_estimated=false`；
- 上游不返回（部分网关流式/精简响应会省略）才按 `len/4` 估算，`usage_estimated=true`，前端/报表要能区分；
- **失败调用也记一行**（`status=error`，token 记 0，`error_code` 记上游错误码）。否则「一个供应商连续失败」在成本报表里看起来是「没被使用」。

### 2.5 测试连接不抛 502

`POST /providers/{id}/test` 的语义是「报告结果」，不是「执行操作」。连接失败、401、模型不存在都以 `200 + {ok:false, message}` 返回，让前端能一次性显示全部诊断信息。只有平台自身问题（供应商不存在 → 404）才用异常。

## 3. 后果与代价

- 新增 `m04_providers`、`m04_usage_events` 两张表；每次调用多一次插入（可接受，索引在 `(team_id, created_at)`）。
- 加密根密钥一旦丢失（`SECRET_KEY` 变更），已存 Key 全部不可解 —— 必须重填。`README` 与部署文档要写明「`SECRET_KEY` 不许随意更换」。
- 多地址故障转移的 60s 地址缓存意味着：IP 变更后最多 1 分钟的不一致窗口。
- 推理模型（如 `glm-5.3-flash`）在 `max_tokens` 太小时只返回 `reasoning_content`，正文为空。适配器会把这种情况变成明确错误（提示调大 `max_tokens`），而不是悄悄返回空字符串。
- 尚不支持：流式（SSE）、函数调用/tool calls、多模态、按 token 计价的自动换算（Day 21 做）、供应商级别的并发限流。

## 4. 后续

| 什么时候 | 做什么 |
|---|---|
| Day 7–8 | M03 Agent 通过 `provider_service.chat()` 调用，Agent 不感知供应商 |
| Day 21 | 按供应商价格表把 token 折算成金额；`m04_usage_events` 加 `cost_micros` |
| Day 26 | 生产环境把 `SECRET_KEY` 接入密钥管理（Docker secret / KMS），并加「密钥轮换」流程 |
| V1.1 | 流式输出 + 连接复用；`kind` 增加 `anthropic` 分支 |
