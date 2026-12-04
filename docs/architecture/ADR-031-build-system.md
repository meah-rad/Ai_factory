# ADR-031 构建系统：独立 builder 侧车、固定模板与镜像版本

- 状态：已接受
- 日期：2026-12-04
- 相关：Day 15 构建系统（ROADMAP）、M08 应用发布中心（MODULES）、沙箱（ADR-005）、工作区（ADR-019）

## 背景

Day 15 要求把「工作区里的代码」变成可运行的镜像：Dockerfile 模板、真实构建、构建日志、
失败处理、版本标识。约束有三条：

1. backend 容器**既没有 docker CLI，也没有挂载 `docker.sock`**，这是 Day 5 起就定下的安全边界
   （沙箱与 backend 共享工作区卷，但不共享宿主 docker 权限）；
2. 构建上下文必须限定在项目工作区内，tag 必须可预测（后续部署按 tag 找镜像）；
3. 内网环境不可靠：`docker.nju.edu.cn` 这类镜像源会对某些 tag 返回 403，构建不能依赖外网。

## 决策

### 1. 新增独立 `builder` 侧车，唯一持有 `docker.sock`

`builder/server.py` 是一个 stdlib HTTP 服务（`ThreadingHTTPServer`，:8200），只暴露：

- `GET /health`；
- `POST /build`，请求体 `{context, dockerfile, tag, labels}`。

它只接受 `/workspaces` 下已存在的目录作为上下文、`^aifactory/apps/[a-z0-9][a-z0-9-]{0,62}:v[0-9]{1,6}$`
的 tag、无 `..` 的相对 Dockerfile 路径；`subprocess.run` 固定 argv，**不经过 shell**；所有请求串行
（`threading.Lock`），避免两个构建同时改写同一个工作区。鉴权用共享密钥 `X-Builder-Token`
（`hmac.compare_digest`）。compose 里只有 builder 挂载 `/var/run/docker.sock`，且只在 internal 网络。

backend 侧走 `httpx`，超时 960 秒；不 import docker SDK、不拼 docker 命令。这样 grep
`backend/app/modules/m08_*` 不会出现 `docker.from_env`，安全边界仍然成立。

### 2. Dockerfile：项目自带优先，否则按技术栈生成并写回

`read_dockerfiles()` 依次找 `Dockerfile`、`docker/Dockerfile`；都没有时按
`detect_stack()`（`package.json`→node、`requirements.txt|pyproject.toml|*.py`→python、
`index.html`→static、否则 unknown）生成一份，**写回工作区**再交给 builder。写回是刻意的：

- 构建可复现：Dockerfile 进入 Git 历史，下一次构建与人工构建看到的是同一份；
- 失败可排障：日志里出现的路径与文件真实存在，用户能直接在编辑器里改；
- 生成规则改进之后，老项目不会被静默改变行为（它已经有自己的 Dockerfile 了）。

### 3. 版本标识用「项目内单调递增 + tag」

`m08_images.version` 是项目内自增整数，`tag = aifactory/apps/<slug>:v<N>`，`(project_id, version)`
与 `tag` 都唯一。`commit_sha` 记录构建时的 HEAD 短 SHA，只作回溯，不参与版本判定——
同一个 commit 可以重复构建（清理缓存、修 Dockerfile），版本号仍要递增，否则 tag 会被覆盖，
部署侧无法回答「v3 到底是哪一次构建」。同一项目同时只允许一个 pending/building 构建
（409 `BUILD_ACTIVE`），避免并发写工作区。

### 4. 失败也是记录

`m08_images` 保存 `build_log`（上限 200,000 字符）、`status`、`error_code`、`exit_code`、
`image_id`、`size_bytes`、`duration_ms`、`finished_at`。builder 返回 422 时 backend 落
`failed + BUILD_FAILED`；连不上 builder 落 `failed + BUILDER_UNAVAILABLE`；后台协程任何未预期
异常由 `_run_build_safe` 兜底落 `failed + BUILD_CRASHED`。**不允许停在 building**——这是
Day 14 测试中心同一原则的延续：状态必须收敛，否则前端会永远转圈。

### 5. 基础镜像固定为本地已有 tag

模板里写死 `python:3.12-slim-bookworm`、`node:22-alpine`、`nginx:1.27-alpine`、`alpine:3.20`。
原因不是审美，而是内网可用性：`python:3.12-slim` 在 `docker.nju.edu.cn` 上 403，构建会卡在
拉取元数据；固定到本机已缓存的 tag 后，构建完全离线可完成。换基础镜像属于显式变更，
需要同时改模板、测试与本节。

## 被否方案

| 方案 | 否决原因 |
| --- | --- |
| backend 直接挂 `docker.sock` 调 docker | 一旦 backend 被 SSRF/命令注入攻破，等于把宿主 root 交出去；侧车把攻击面收窄到「固定 argv 的构建」 |
| 在 backend 里用 docker SDK | 同样是 socket 权限问题，且 SDK 版本与宿主 daemon 耦合 |
| 构建时不落库、只返回日志 | 失败不可回看，前端无法轮询，部署也找不到镜像来源 |
| tag 用 commit SHA | 同一 commit 重复构建会互相覆盖；部署侧还需要另一套「逻辑版本」映射 |
| 构建时 `--network=host` | Docker Desktop 上语义不一致，且构建不需要宿主网络 |
| 每次都重新渲染 Dockerfile（不写回） | 用户改不了、Git 里看不到，失败时日志路径指向不存在的文件 |

## 后果

- 新增一个必须一起启动的服务 `builder`；它不可用时构建失败但平台其余功能不受影响。
- `m08_images` 成为「镜像 — 版本 — 构建日志」的唯一事实源；部署（Day 16）只按 tag 引用镜像。
- 内网镜像源问题被固定 tag 规避，但升级基础镜像需要人工预拉取（已写进 README 的离线提示）。
- 构建是串行的；并发构建项目会排队。当前规模（单机内部平台）足够，扩容时再改成任务队列。
