# ADR-019 工作区与沙箱：文件系统是代码的唯一事实来源，命令在独立沙箱容器里跑

- **状态**：已接受（Day 5）
- **日期**：2026-12-03
- **影响模块**：M06（owner）、M03/M07/M08（通过 exec 与文件接口消费）
- **相关**：`ARCHITECTURE.md` §7（安全边界），`MODULES.md` M06，`API_CONVENTIONS.md` §9.0.2

---

## 1. 问题

M06 要给 AI 一个「能真的改代码、跑测试、提交 Git」的地方。三件事必须同时成立：

1. **代码不落库**：V1.0 用 PostgreSQL 存业务数据，但代码是文件、版本是 Git。把源码塞进数据库会立刻和 Git 分叉，也让「用户能直接在磁盘上看到项目」变成不可能。
2. **Agent 不能拿到平台密钥**：backend 容器里有 `SECRET_KEY`、`DATABASE_URL`、`REDIS_URL`。如果 Agent 的命令在 backend 进程里执行，一条 `env` / `cat /proc/1/environ` 就把所有密钥带走。
3. **不能给 Agent Docker Socket**：`ARCHITECTURE.md` §7 与 30 天计划 Day 26 都明确禁止。挂 `/var/run/docker.sock` 等于把宿主机 root 交给模型。

## 2. 决策

### 2.1 工作区是磁盘目录，数据库只存元数据

```
/workspaces/                     ← WORKSPACE_ROOT（backend 与 sandbox 共享命名卷）
└── <team_slug>/
    └── <project_slug>/          ← 每个项目一个 Git 仓库
        ├── .git/
        ├── .gitignore
        └── ...                  ← Agent 生成的文件
```

- 路径由「团队 slug + 项目 slug」确定性推导，**不落库**：项目改名不会移动目录（`slug` 在创建时生成且不随改名变化），避免 M03 的会话、M08 的构建记录指向旧路径。
- 团队 slug 前缀保证跨团队同名项目不冲突；目录权限统一 10001（backend 与 sandbox 共用同一 uid）。
- 文件列表**不缓存**：目录就是事实，缓存只会让「Agent 改了但界面没变」这种问题查半天。

### 2.2 命令在独立 sandbox 容器里执行，backend 不碰 Docker Socket

新增 `sandbox` 服务（`sandbox/`，FastAPI，端口 8100，只接 `internal` 网络）：

| 接口 | 作用 |
|---|---|
| `GET /health` | 就绪探针 |
| `POST /exec` | `{cwd, argv, timeout_seconds, env}` → `{exit_code, stdout, stderr, duration_ms, truncated, timed_out}` |

backend 通过 `SANDBOX_URL`（默认 `http://sandbox:8100`）+ `X-Sandbox-Token` 调用它；沙箱不可达时返回 503 `SANDBOX_UNAVAILABLE`，**不降级为本地执行**（降级等于悄悄绕过安全边界）。

**为什么不是 backend 直接 `subprocess`**：那样 Agent 与平台共享进程、环境变量、文件系统视图。一次 `env` 就泄漏全部密钥；一次 `rm -rf /` 就是平台自杀。沙箱是**另一个容器**，只有它自己的环境（无数据库连接串、无 JWT 密钥）、自己的用户、自己的可写目录。

**为什么不是「每个项目一个容器」**：那需要 backend 持有 Docker Socket 或一个受控的部署服务（Day 16 才有）。Day 5 先做「单沙箱 + 路径隔离 + 命令白名单 + 资源限额」，把「能执行」这条路打通；Day 16 的 `deploy-service` 再把「每个应用一个容器」补上，那条路才需要编排能力。

### 2.3 命令白名单与参数校验（沙箱侧，不信任调用方）

允许的 argv[0]（basename 比对）：

`git, node, npm, npx, pnpm, python, python3, pytest, pip, ls, cat, head, tail, wc, grep, find, mkdir, cp, mv, rm, test, printf`

限制：

| 项 | 上限 | 理由 |
|---|---|---|
| `timeout_seconds` | 120（默认 30） | 防止 `npm install` 或死循环占死沙箱 |
| argv 长度 | 64 | 防止构造超长参数绕过检查 |
| stdout / stderr | 各 256 KB（截断标记 `truncated`） | 防止 `cat /dev/urandom` 打爆内存与日志 |
| `cwd` | 必须是 `WORKSPACE_ROOT` 下的真实路径 | `realpath` 之后比对前缀，符号链接逃逸也拦 |
| 参数里的绝对路径 | 必须同样在根内 | 否则 `cat /etc/passwd` 就能读沙箱里的敏感文件 |
| `..` 段 | 拒绝 | 同上，`git -C ../../..` 这类写法一并挡住 |

**不用 `shell=True`**：没有 shell 就没有管道、重定向、`;` 注入。Agent 需要组合命令时，由它自己写脚本文件再 `python script.py`（这也是我们希望的形态）。

### 2.4 文件接口的路径安全（backend 侧）

`_safe_join(root, relative)` 五道检查：拒绝绝对路径；拒绝 `.`/`..` 段；拒绝空字节；`realpath` 后必须以 `root + sep` 开头（防符号链接）；目标父目录也必须在根内。任何一条不过 → 400 `WORKSPACE_PATH_ESCAPE`。

文件读写上限：读 1 MB、写 2 MB；树最多 2000 条、深度 8，跳过 `.git` / `node_modules` / `.next` / `__pycache__`。超限返回 413 或裁剪（`truncated: true`），不静默。

### 2.5 容器加固（compose）

```yaml
read_only: true
tmpfs: ["/tmp:size=64m"]
cap_drop: ["ALL"]
security_opt: ["no-new-privileges:true"]
mem_limit: 1g
pids_limit: 256
networks: [internal]      # 没有 edge，宿主不可直连
```

工作区卷是唯一的可写位置（`read_only: true` 的例外）。

## 3. 被否决的方案

| 方案 | 否决原因 |
|---|---|
| backend 进程内 `subprocess` 执行 Agent 命令 | Agent 能读到 backend 的环境变量与文件系统，密钥直接泄漏 |
| 挂 `/var/run/docker.sock` 让 backend 起容器 | 等于把宿主机 root 交给模型；Day 26 明令禁止 |
| 每个项目一个沙箱容器（Day 5） | 需要 Docker Socket 或部署服务；Day 16 才具备条件，现在做是提前引入复杂度 |
| 代码存 PostgreSQL（`m06_files` 表） | 与 Git 分叉；用户无法在磁盘上直接看到项目；大文件与二进制无法处理 |
| 用 `shell=True` 支持管道 | 注入面完全打开，白名单形同虚设 |
| 沙箱不可用时回退到本地执行 | 安全边界在故障时静默失效，比不可用更糟 |
| 只做路径字符串检查、不做 `realpath` | 符号链接一条 `ln -s /etc passwd` 就绕过 |

## 4. 后果与代价

- **正面**：Agent 拿到的是一个没有平台密钥、没有 Docker Socket、资源受限的执行环境；backend 侧文件接口与沙箱侧校验**双重**防越界（不信任任何一方）。
- **代价**：
  - 所有项目共享一个沙箱容器：CPU/内存争用会互相影响（Day 28 压测时量化）；进程命名空间共享意味着「进程级隔离」没有，只有路径级隔离。
  - 沙箱里没有 `npm install` 的离线缓存，首次装依赖要联网（`internal` 网络当前可出网，Day 26 收紧出口白名单）。
  - 白名单是「最小可用」而非「完整」：Day 11 工具调用会按需扩充，每次扩充都要过一遍参数校验。
- **遗留**：
  - 每项目一容器 + 受控 `deploy-service`：Day 16。
  - 沙箱内 CPU/内存 per-exec 限额（当前是容器级）：Day 28。
  - 出口域名白名单（只允许 npm/pypi/GitHub）：Day 26。
  - 工作区配额（单项目最大磁盘占用）：Day 28 与日志容量一起做。
