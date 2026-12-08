# 脚本（Windows PowerShell 5.1）

> 本机只有 Windows PowerShell 5.1（没有 `pwsh` 7），所以入口统一写 `powershell`。
> 脚本文件必须是 **UTF-8 with BOM**：无 BOM 时 5.1 会按 GBK 解析中文注释并报出
> `Missing closing '}'` 之类的假语法错误。用编辑器改完请确认前三个字节是 `EF BB BF`：
>
> ```powershell
> [System.IO.File]::ReadAllBytes('scripts/check.ps1')[0..2] -join ','
> # 239,187,191
> ```
>
> 用 `edit`/`write` 工具改完 .ps1 后 BOM 会丢，重新编码一次：
>
> ```powershell
> $p='scripts/check.ps1'
> $t=[System.IO.File]::ReadAllText($p,[Text.Encoding]::UTF8) -replace "`r`n","`n" -replace "`n","`r`n"
> [System.IO.File]::WriteAllText($p,$t,(New-Object System.Text.UTF8Encoding($true)))
> ```

## 一键自检

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check.ps1
```

检查项（任何一项失败即以非 0 退出码结束，便于接 CI）：

1. docker compose 配置语法正确
2. 七个服务容器全部运行且 healthy（builder 是 Day 15 的构建侧车，traefik 是 Day 16 的入口代理）
3. **文档一致性**：ADR-015 / ADR-016 文件存在、`MODULES.md` 含 M11 契约、
   `ARCHITECTURE.md` 已登记 ADR-16、架构/模块/接口/README/ROADMAP 中不再有 `M01–M10` 陈旧引用
4. `/health` 返回 200 且 database / redis 均为 ok
5. **前端三语页面**：`/` 必须 307 到默认语言；注册表里每种语言的首页与登录页都要 200、
   `<html lang>` 正确、且渲染出该国词典里的文案（语言清单从快照读，加语言后自动多测一种）
6. **语言资源一致性**（调用 `check-i18n.ps1`）
7. **后端分层契约**（`import-linter`，必须 `19 kept, 0 broken`；M01–M08 各模块分层 + HTTP 层不直连 repo）
8. **认证与权限**（`check-auth.ps1`）
9. **项目管理**（`check-project.ps1`）
10. **开发工作区与沙箱**（`check-workspace.ps1`）
11. **模型接入与计量**（`check-models.ps1`，真实调用）
12. **Agent 框架**（`check-agents.ps1`，真实调用）
13. **任务编排 DAG**（`check-graph.ps1`，真实跑图）
14. **Skill 中心**（`check-skills.ps1`，真实调用一次模型）
15. **工具调用**（`check-tools.ps1`，真实写文件 + `git status`）
16. **开发流水线**（`check-day12.ps1`，真实跑 CRUD 需求到测试通过）
17. **工作区可视化**（`check-day13.ps1`，编辑读回 / diff / 提交后干净 / 团队隔离）
18. **测试中心**（`check-day14.ps1`，真实运行 / 失败归因 / 通过率趋势 / 团队隔离）
19. **构建系统**（`check-day15.ps1`，真实构建镜像 / 版本自增 / 失败收敛 / 团队隔离）
20. **应用部署**（`check-day16.ps1`，真实容器 / Traefik 路由 / 启停 / 冲突与隔离）
21. **运行与使用分析**（`check-day17.ps1`，容器状态/采样/日志/重启 / access.log 采集 / PV·UV·评分 / 隔离）
22. **回滚与资源上限**（`check-day18.ps1`，v1→v2→回滚 v1 / 端口与 Traefik / 容器上限 inspect / 巡检 dry-run / 隔离）
23. **端到端生产**（`check-day19.ps1`，一条需求跑完 PRD→任务→开发→测试→构建→部署→验证 / 八段审计 / 容器上限 / 取消与重试 / 隔离）
24. **权限与项目白名单**（`check-day20.ps1`，owner/admin/member/viewer 四账号 / `deploy:execute` / 项目名单外 404 / scorecard 与 CSV 两档）
25. **成本与可观测性**（`check-day21.ps1`，价格快照 / 成本估算 / 按 Agent 归因 / 调用事件 / 项目成本视图 / Prometheus）
26. **模板中心**（`check-day22.ps1`，三内置模板 / 实例化 8 文件 / 构建部署 / `aif_sid` 与 beacon / 复制 / 初始化 / 负例）
27. **应用市场**（`check-day23.ps1`，上架 / 搜索 / 详情计数 / 复制安装 / 下架与重新上架 / 私有可见性）
28. **开发可视化与运营看板**（`check-day24.ps1`，overview/CSV、项目 Skill 绑定/固定/解绑、增量开发、跨团队 404）
29. **安全加固**（`check-day26.ps1`，审计日志 / 路径逃逸 / 容器隔离）
30. **异常恢复与备份**（`check-day27.ps1`，中断恢复 / 自动重启 / 汇总补算 / DB 备份）
31. **性能、日志与留存**（`check-day28.ps1`，小并发压测 / 日志轮转与指标 / 索引 / 30 天保留清理）

## check-day23.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day23.ps1
```

用 `crud-admin` 模板实例化项目并构建/部署，然后上架市场：断言列表/搜索命中、详情自增
`view_count`、修改标题、复制生成新项目并 `install_count+1`、下架后默认列表不可见但
`include_inactive=true` 可见、重新上架、改为 private 后另一成员详情 404 且列表不出现；
最后停止部署并删除两个项目。

## check-day22.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day22.ps1
```

断言三个内置模板与 8 文件清单；用 `crud-admin` 实例化 → 工作区文件齐全 → 构建 → 部署 →
页面含「客户管理后台」、响应种 `aif_sid` cookie、beacon 204；复制出 `crud-admin-team`；
空项目 `internal-tool/initialize` 写 8 文件；重复套用 422。

## check-day21.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day21.ps1
```

用 `.secrets/providers.local.json` 里的 `gpt-6*`（A6API）真实调用一次 Agent（约 5 秒），
断言：Provider 模型单价落库；`/providers/usage` 的成本 > 0 且按 Agent 归因；
`/providers/usage/events` 的事件含 `cost_usd` 与 Agent 快照；`/projects/{id}/cost-view`
的 `ai_cost_usd` 非零、`by_model` 有该模型；`/metrics` 含 `aif_containers_live` 与
`aif_model_{requests,tokens,cost_usd}_total_24h`。测试优先用 gpt-6，不依赖 deepseek 速度。

## check-day20.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day20.ps1
```

四账号矩阵（约 20 秒，无需模型）：owner 建团队并邀请 admin/member/viewer；
viewer 建项目 403、写 Skill 403、改部署目标 403、usage 403、scorecard 200、导出 403；
member 建项目 201、写 Skill 201、写 Provider 403、部署 403、usage 200、导出 403；
admin 写 Provider 201、设部署目标 200、导出 200。项目白名单：owner 给项目加 viewer 后，
未列出的 member 变 404、owner 仍 200、项目 viewer 可读不可写；再加 editor 后可写但仍不能
部署；移除后 404；跨团队 404。

## check-day19.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day19.ps1
```

真实跑一次「无人工写代码」的生产（约 2–20 分钟，取决于模型速度）。需要
`.secrets/providers.local.json` 里的 `deepseek*` 供应商。断言：创建团队/项目后，用
planner/architect/coder/tester 四角色提交一条需求；40 分钟内八段全部 `succeeded`，
`app_url` 返回 200 且含约定文案；生产容器 `docker inspect` 的 memory=23296m、
NanoCpus=10、PidsLimit=512；取消在段边界生效、重试生成新 Run；跨团队 404；最后清理容器与路由。

> 脚本必须保存为 **UTF-8 with BOM + CRLF**。**每次用编辑工具改完都要重新加 BOM**，
> 否则 Windows PowerShell 5.1 按 GBK 解析中文，会报 `Missing '}'` 之类的假语法错误。

## check-day18.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day18.ps1
```

真实构建并部署两个版本后回滚（约 60–150 秒）。断言：v1 部署成功且 `docker inspect`
的 memory/swap 为 23296m、NanoCpus=10、PidsLimit=512；v2 覆盖后 v1 容器被删除、记录为
`stopped`；有运行版本时启动旧版本 422；回滚创建 `revision=3` 且 `rolled_back_from` 指向 v1，
端口与 Traefik 都返回 v1 内容、v2 容器被删除；当前版本回滚自身 422；后端巡检 dry-run
的 keep 非空且无孤儿；停止后启动已清理容器 404 `CONTAINER_NOT_FOUND`；跨团队与未知
部署 404；builder 平台限额 2 CPU / 4 GiB。

> 脚本必须保存为 **UTF-8 with BOM + CRLF**：Windows PowerShell 5.1 会把无 BOM 的 UTF-8
> 按 GBK 解码，汉字尾字节可能吞掉后面的引号，导致 here-string/语法解析失败。

## check-day17.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day17.ps1
```

真实部署后验证运行与使用分析（约 40–120 秒）。断言：运行总览 `running`、无异常；
`POST /runtime/sample` 后采样列表非空；容器日志非空；重启后仍经 Traefik 访问成功；
经 Traefik 访问 5 次（含一个 500）后 `POST /analytics/ingest` 的 `events ≥ 1`；
`GET /projects/{id}/usage` 的 `pv/uv ≥ 1`、`errors_5xx ≥ 1`、`points` 非空；
团队 `GET /analytics/apps` 包含该项目；非法 range 422、成员采集 403、跨团队 404。

> 采集依赖 Traefik 的 JSON access.log（`aif-traefik-logs` 卷只读挂到 backend）。
> 若日志尚未落盘，脚本里的等待与再次采集可兜底；`skipped` 表示无法解析的行。
> `docker:27-cli` 基础镜像受内网镜像源 403 影响时，用 `docker build --pull=false` 重建 builder。
## sync-locales.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\sync-locales.ps1
```

从 `GET /api/v1/i18n/locales` 拉语言注册表，生成两样东西：

- `frontend/config/locales.json`：前端构建期快照（middleware 在边缘运行，不能连数据库）；
- `frontend/i18n/messages.generated.ts`：把「数据库里的语言清单」桥接成打包器能静态看到的
  `import` 语句（Next 不接受 `import(\`../messages/${locale}.json\`)` 这种动态路径）。

> 用 `WebClient` + 显式 UTF-8 解码，而不是 `Invoke-RestMethod`：后者在响应头不带 charset 时
> 按 ISO-8859-1 解码，会把「简体中文」「Tiếng Việt」写成乱码，而且乱码会被原样编译进镜像。
> 后端现在也会显式返回 `charset=utf-8`，两道保险。

## check-i18n.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-i18n.ps1
```

校验：

1. 快照自身合法：非空、`default_locale` 在列表内、`fallback_code` 指向启用语言、`direction` 合法
2. 注册表里每种语言都有 `frontend/messages/<code>.json`，且没有多余词典
3. `messages.generated.ts` 的 `bundledLocales` 与注册表一致
4. 所有词典 key 集合完全一致（数组长度也算，避免「加了一条文案只翻了一种语言」）
5. 没有空文案
6. 快照里的语言名不是乱码（UTF-8 被当 ISO-8859-1 解码的指纹：`Â-õ` + `0x80-0xBF` 组合）
7. 手写代码（`app/ components/ lib/ i18n/ middleware.ts`）里不出现硬编码语言代码

## check-models.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-models.ps1
```

凭据从仓库根的 `.secrets/providers.local.json` 读取（`{ "providers": [{ "name", "base_url", "api_key", "model", "resolve_ips"? }] }`），
该目录已被 `.gitignore` 忽略，**脚本本身不含任何真实 Key**。缺少文件时脚本直接报错退出，
而不是静默跳过 —— 否则「模型接入没验证」会伪装成「自检通过」。
可选的 `resolve_ips`（逗号分隔 IP）会原样传给接口：供应商域名解析到不可达节点时，
用它固定可用地址（等价于 hosts 记录，SNI 与证书校验不变）。

断言：两个供应商创建成功且只回 `****abcd`、响应里不出现明文 Key、连接测试 `ok`、真实调用返回非空正文、
token 计量 > 0 且写了用量事件、`/providers/usage` 随调用增长并按模型分组、跨团队 404、
换 Key 后只暴露新尾 4 位、停用后调用 409 `MODEL_PROVIDER_DISABLED`、删除后 404。

## check-agents.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-agents.ps1
```

需要 `.secrets/providers.local.json`（会真实调用一次模型，约 60 秒）。断言：四个模板、创建 201 且版本为 1、
同名 409 `AGENT_NAME_EXISTS`、结构化执行 `status=ok` 且 `data` 非空、token > 0、改行为字段 → 版本 2、
只改元数据不产生版本、运行记录非空、跨团队 404、他人团队列表为空、停用后执行 409 `AGENT_DISABLED`、
删除后 404。

> `max_tokens` 用的是 **2000**：`deepseek-flash` 是推理模型，但实测一次结构化输出约 1000 tokens；
> 截断时接口返回 422 `AGENT_OUTPUT_INVALID` 且 `details.hint` 说明是长度问题，不是「模型不会输出 JSON」。

## check-graph.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-graph.ps1
```

需要 `.secrets/providers.local.json`（真实跑两张图，**约 3 分钟**；供应商延迟会影响时长）。
脚本按角色分工：planner/architect/coder/tester 用 `deepseek` 供应商（`max_tokens` 分别
2000/4000/6000/3000），另一路 plain 供应商用于对照。

断言：空团队 `from-template` → 409 `GRAPH_ROLE_MISSING`（`details.missing` 非空）；
成环图 → 422 且 `details.nodes` 至少两个；菱形图（planner → architect ‖ coder → tester）→ 202、
轮询到 `succeeded`、节点顺序正确、**architect 与 coder 的 started_at/finished_at 时间重叠**（并行的证据）、
每节点 `total_tokens>0`；`running` 时暂停 → `paused`、恢复 → 继续到 `succeeded`；
终态暂停/取消 → 409 `GRAPH_INVALID_STATE`；已成功节点重试 → 409；跨团队 404 `GRAPH_NOT_FOUND`；
他人团队列表为 0；删除 204 后 404。

## check-skills.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-skills.ps1
```

需要 `.secrets/providers.local.json`（会真实调用一次模型，约 10–20 秒）。断言：
非法 SKILL.md → 422 `SKILL_MANIFEST_INVALID`；导入 v1 → 201 且 `current_version=1`；
同内容重复导入 → 409；发布 v2 后 `current_version=2`、`GET .../versions/1` 原文不变；
semver 复用 / 同内容 → 409；key 不匹配 → 422；preview 字符数 > 0；停用后 preview 归零、启用恢复；
绑定不存在的 slug 建 Agent → 422；绑定后真实执行，输出首行出现 skill 正文要求的 `SKILL-OK`，
`run.skills[0].injected=true` 且版本正确；跨团队 404 `SKILL_NOT_FOUND`；另一团队可用同名 slug 独立导入。

> 临时账号/团队/Skill 都带随机后缀，不会污染已有数据；Skill 不提供删除，测试数据保留是刻意的
> （版本历史本身就是审计对象）。

## check-day14.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day14.ps1
```

不需要模型凭据，约 15–30 秒（真实在沙箱里跑 unittest）。断言：写 2 条通过用例 → `passed`、`total=2`、`exit_code=0`；再写 `tests/test_fail.py`（断言失败 + KeyError）→ `failed`、`total=4`、`error_code=TEST_CASES_FAILED`，失败用例归因 `assertion`、`file_path=tests/test_fail.py`、`line_no=6`、消息含 `1 != 2`、堆栈非空，异常用例归因 `runtime`；汇总为 6 条用例、4 条通过、通过率 `0.6667`、2 个趋势点；历史倒序；不存在的运行 → 404 `TEST_RUN_NOT_FOUND`；另一团队读运行 → 404、读历史 → 404 `PROJECT_NOT_FOUND`；member 可读、可触发。
## check-day15.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day15.ps1
```

真实走一次 docker 构建（首次可能要拉基础镜像；本机已缓存时约 2–10 秒）。断言：写 `app.py`
（stdlib HTTP 服务）与 `requirements.txt` → Dockerfile 预览 `stack=python`、`source=generated`、
含 `EXPOSE 8080` 与启动命令；POST 构建 202 → 轮询到 `succeeded`、退出码 0、`image_id` 非空、
镜像大小 > 0、日志含 `naming to`/`Successfully tagged`，且宿主机 `docker image inspect` 命中；
第二次构建版本自增到 v2；不存在的构建 → 404 `BUILD_NOT_FOUND`；另一团队读构建 → 404、
读项目构建历史 → 404 `PROJECT_NOT_FOUND`；member 可读。

> 基础镜像固定为本地已有的 tag（`python:3.12-slim-bookworm` 等）。内网镜像源
> `docker.nju.edu.cn` 对部分 tag 返回 403，换 tag 前先 `docker pull` 到本机。

## check-day16.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day16.ps1
```

真实构建 + 真实启动容器 + 真实 HTTP 访问（约 30–90 秒）。断言：构建 v1 后 `PUT /deploy-target`
分配 9100–9199 端口且回读一致；`POST /deployments` 202 → 轮询 `deployed`、`revision=1`、
容器名 `aif-app-*`；直连端口与 Traefik `Host` 都返回应用内容；`docker inspect` 状态 running
且带 `traefik.enable=true`；stop → `stopped`、直连不通，start → `deployed` 且可访问；
第二次部署 `revision=2`；域名被别的项目占用 → 409 `DEPLOY_TARGET_CONFLICT`；未构建的镜像 →
422 `DEPLOY_IMAGE_MISSING`；不存在的部署 → 404 `DEPLOYMENT_NOT_FOUND`；跨团队 404。
脚本结束会停掉本次启动的容器。

> Traefik v3.1 的 Docker provider 与 Engine 29（最低 API 1.44）不兼容，路由由 builder 写
> `aif-traefik-dynamic` 卷的 file provider YAML（停止时改名为 `.yml.off`）。
> PowerShell 5.1 的 `Invoke-WebRequest` 在响应无 charset 时会把 `.Content` 当字节数组，
> 本脚本统一用 `curl.exe`；`docker inspect` 的 Go 模板引号会被 PS 剥掉，改读 `{{json .Config.Labels}}`。

## check-tools.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-tools.ps1
```

需要 `.secrets/providers.local.json`（真实调用一次模型，约 20–40 秒）。断言：
`GET /agents/tools` 恰好 7 个工具；用未注册的工具名建 Agent → 422 `AGENT_TOOL_UNKNOWN`；
带工具的 Agent 不带 `project_id` 运行 → 422 `AGENT_PROJECT_REQUIRED`；建项目 + 初始化工作区后
真实运行，模型调用 `write_file` 写 `tools-day11.txt`（内容 `TOOL-OK`）再 `git_status`：
`run.status=ok`、`tool_calls >= 2` 且全部 `ok`、文件内容可从工作区接口读回、
`m03_agent_tool_calls` 有对应行；跨团队读该 Agent → 404 `AGENT_NOT_FOUND`。

> Architect/Coder 使用 `deepseek-flash`（推理模型）：预算给太大（如 14000）会被网关 504，
> 给太小会被推理占满而正文为零（`MODEL_PROVIDER_ERROR`，`upstream_code=length`）。
> 实测 1200–6000 可用，见脚本里的注释。

## check-day13.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day13.ps1
```

只断言接口语义，约 10 秒。断言：写 `src/app.py` v1 并提交 → 目录树含 `src` 与
`src/app.py`；覆盖写 v2 后读回一致；`git/status` 的条目状态为 ` M`；已提交文件的 diff
同时含 `-'v1'` 与 `+'v2'` 行和 `@@`；未跟踪的 `README.md` diff 有 `new file mode` 与
`+# demo`；全量 diff 同时包含两个文件；提交后 `dirty=false`、单文件 diff 为空、`git log`
至少 3 条且首条不是旧提交；`path=../etc/passwd` → 400 `WORKSPACE_PATH_ESCAPE`；
另一团队读 diff → 404 `PROJECT_NOT_FOUND`；member 可读 diff → 200。

## check-day12.ps1
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-day12.ps1
```

需要 `.secrets/providers.local.json`（真实跑完整开发链路，约 5–10 分钟）。断言：
建四个角色 Agent 后用非法角色调用 → 422 `DEV_AGENT_MISSING`；`POST /dev-runs` → 202，
同项目再发一次 → 409 `DEV_RUN_ACTIVE`；轮询到 `succeeded`、`test_exit_code=0`；
步骤表齐全 `plan/design/code/test/tester`；工作区里真实生成 `app.py` 与 `tests/test_*.py`；
`GET /dev-runs?project_id=` 能查到；跨团队 404 `DEV_RUN_NOT_FOUND`；终态取消 → 409 `DEV_RUN_NOT_CANCELLABLE`。

> Architect/Coder 是推理模型，`max_tokens` 给足（12000+），否则推理占满预算、正文为零会得到
> `MODEL_PROVIDER_ERROR`（`upstream_code=length`）。

## test.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\test.ps1
```

把 `tests/` 拷进 backend 容器，在 `/app` 下跑 `pytest`（141 条）：

- `tests/test_skill_parser.py`：SKILL.md 的合法解析、校验和稳定/敏感、正文提取、BOM、
  front-matter 每种非法字段（缺字段、key 非法、semver 非法、超长、tags 非列表、非法 YAML、超大文件）。
- `tests/test_deploy_rollback.py`：回滚资格、容器名、缺容器识别、`rolled_back_from` schema。
- `tests/test_production_pipeline.py`：八段固定顺序、JSON 提取、任务归一、开发需求拼装。
- `tests/test_error_registry.py`：每个 `AppError` 子类的 `(code, status_code)` 必须与
  `API_CONVENTIONS.md §8` 一致；源码中的 `code="..."` 字面量也必须登记（`graph_runner` 的
  执行级错误码与 `PRODUCTION_*` 阶段级错误码除外）。这能防止「临时造一个文档里没有的错误码」。
- `tests/test_tool_runtime.py`：工具 schema 形状、注册/排序/重复注册、`specs_for` 顺序与缺名、
  未知工具与 `AppError` 的 `ToolOutcome` 映射、上下文与参数透传（async 用 anyio，不额外装插件）。

CI（`.github/workflows/ci.yml`）在 push/PR 时跑同样的测试 + `lint-imports` + 前端
`typecheck`/`build`，本地跑这一个脚本即可对齐。

## backup.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup.ps1
powershell ... -Keep 30 -SkipWorkspaces        # 只备份数据库
```

产物在 `backups/aifactory-yyyyMMdd-HHmmss/`：`db.dump`（pg_dump 自定义格式，支持
`pg_restore` 选择性恢复）、`workspaces.tar.gz`（`aif-workspaces` 卷，默认包含）、
`certs.zip`（`deploy/certs/`，存在才打）、`manifest.json`（时间、commit、SHA256）。
默认保留最近 14 份。备份含密文 API Key 与工作区代码，`backups/` 已在 `.gitignore`。

## reset-dev.ps1

```powershell
# 安全模式：只删 @example.com 测试账号与其创建后无成员的团队（保留真实账号）
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\reset-dev.ps1 -PruneTestData

# 彻底模式：TRUNCATE 全部用户与团队（团队级数据级联清空，locales 保留）
powershell ... -File .\scripts\reset-dev.ps1 -Full      # 需输入 RESET 确认
```

先跑 `backup.ps1`。安全模式会先清掉指向待删 Agent 的 `m03_task_nodes`（该外键是
`RESTRICT`，否则删团队会失败），再删用户与团队，最后只清 `created_by` 已置空且无成员的
孤儿团队。清理后测试账号需要重新注册（自检脚本会自动建）。

## 常见坑记录

- `docker compose build ... 2>&1 | Select-Object -Last 3` 在 5.1 下会因 docker 往 stderr 写进度而
  触发 `NativeCommandError`，甚至让构建被中断却看不出来 —— 用 `*>&1 | Out-Null` 或 `*>&1 | Tee-Object`
  把全部输出收进日志再读。
- `docker compose ps` 才是容器状态的唯一依据，退出码不可靠。
- **curl 的 `-X` 必须大写**：`-X Post` 会被 h11 判为 `Invalid HTTP request received.`（400），
  而响应体是空的，看起来像「后端 400 校验失败」。脚本里统一 `POST/GET/PATCH/DELETE`。
- `ProviderOut.api_key_last4` 返回的是**脱敏字符串** `****UHcy`，不是裸的 4 位；断言时要拼前缀。
- 前端新增页面后必须 `docker compose build frontend && up -d frontend`：`up -d` 在镜像未变时
  不会重建容器，路由会一直是 404（`.next/server/app` 里没有该目录就是没编进去）。
- **长耗时的后端调用不要只靠前端代理验证**：Agent 一次执行 50–70s，Next 的 rewrite 代理会
  `socket hang up (ECONNRESET)` 并给浏览器 500，而后端日志是 200 —— 已用
  `experimental.proxyTimeout` 放宽到 3 分钟；怀疑「后端 500」时先看 `docker compose logs frontend`。
- 前端 `apiRequest(path, init, { auth })`：`auth` 是**第三个参数**，写进 `init` 会被 TS 拒绝
  （`'auth' does not exist in type 'RequestInit'`）；`body` 要自己 `JSON.stringify`。
- **`.ps1` 必须带 UTF-8 BOM**：Windows PowerShell 5.1 无 BOM 时按 GBK 解析中文，会吞引号并报
  `You must provide a value expression following the '/' operator`。用编辑工具改完脚本后要补 BOM
  （`[IO.File]::WriteAllText($p, $text, [Text.UTF8Encoding]::new($true))`）。
- `docker compose cp` 把文件写进容器后属主是 root；再次覆盖/删除要用 `exec -u 0`，否则 `Permission denied`。
## clean-deploy-acceptance.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\clean-deploy-acceptance.ps1
```

在隔离的 Compose 项目（`farchclean`，端口 8088/18000/13000、应用端口 9200-9299）上启动整套服务，验证空库迁移到 head、注册/团队/模型/Agent/项目/一句话生产/部署/访问/资源上限，结束后 `down -v` 清理。`-KeepStack` 保留现场，`-SkipAcceptance` 只起栈。

## check-day29.ps1

干净安装后的业务验收：首用户注册、空库团队为 0、建团队、配 deepseek Provider、四角色 Agent、建项目与需求、跑 M12 生产流水线到八段成功，并校验 `app_url`、容器资源上限与 `/metrics`。

## export-openapi.ps1

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\export-openapi.ps1
```

从运行中的 backend 导出 OpenAPI 3.1 到 `docs/openapi.json`。
