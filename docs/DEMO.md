# 演示案例（V1.0）

一条 10–20 分钟可讲完的演示线：从空平台到"一个能访问、能部署、能回滚、能被运营分析的应用"。

---

## 场景：团队需要一个「客户管理后台」

### 第 0 步：环境（1 分钟）

```bash
docker compose ps          # 7 个服务 healthy
curl -s localhost:8000/health
```

打开 `http://localhost:3000`，用演示账号登录。平台界面使用 3000 端口，已部署应用使用部署接口返回的 `url`（`http://<DEPLOY_PUBLIC_HOST>:<host_port>`）。

---

### 第 1 步：模板 30 秒起一个应用（可选暖场）

1. 左侧导航 研发资源 → 流程模板。
2. 选「CRUD 管理后台」→ 用模板创建项目，名称 `客户管理后台`。
3. 项目 → 构建 → 部署。
4. 打开部署接口返回的 `url`（`http://<DEPLOY_PUBLIC_HOST>:<host_port>`）：能新增/删除客户，页面底部有健康检查。

讲解点：模板是代码内置、文件快照写入工作区，零第三方依赖。

---

### 第 2 步：一句话生成一个应用（主戏，8–15 分钟）

1. 项目 → 新建，需求填：

   > 用 Python 标准库实现一个客户管理 Web 服务：监听 0.0.0.0:8080；GET / 返回 HTML 页面，标题「客户管理后台」，包含 Hello V1 字样；POST /api/customers 新增客户；GET /api/customers 返回列表；附一个 unittest。

2. 项目 → 一键生产，修复轮数 1。
3. 观察八段进度：

   `需求 → PRD → 任务 → 开发 → 测试 → 构建 → 部署 → 可访问验证`

   开发页可看到每个 Agent 的步骤、耗时、tokens 与测试输出。
4. 完成后页面给出应用地址，点开即可访问。

讲解点：这不是"生成代码片段"，而是真实写工作区、跑单元测试、构建镜像、部署容器、验证 HTTP 200。

---

### 第 3 步：改一版并回滚（3 分钟）

1. 项目 → 开发，勾选"基于已有代码增量开发"，需求填：

   > 把首页标题改成「客户管理后台 V2」，其余接口不变。

2. 跑完后构建 → 部署。
3. 访问应用，确认 V2。
4. 项目 → 部署 → 历史版本 → 对 V1 点「回滚到此版本」。
5. 刷新应用：回到 V1；部署历史新增一条 revision，标记"回滚自 v1"；V2 容器已停止并清理。

讲解点：回滚不是改指针，而是用旧镜像重新部署，可审计。

---

### 第 4 步：测试与质量（1 分钟）

- 项目 → 测试：看测试运行、用例通过/失败。
- 项目 → 使用分析：PV/UV、错误率、P95、AI 成本与每 UV 成本。
- 左侧导航 分析与洞察 → 使用分析：团队总览按评分排序，展开看流量/深度/质量/留存因子与 A/B/C/D 建议。

---

### 第 5 步：市场与协作（1 分钟）

1. 项目 → 市场 → 上架，填标题/简介，可见性"团队"。
2. 换一个成员账号：市场能看到卡片（本周 UV、评分、周环比），点"复制"得到新项目。
3. 私有条目只有发布者与 owner/admin 可见。

---

### 第 6 步：权限与审计（1 分钟）

1. 团队 → 成员：把演示账号改成 `viewer`，刷新页面：写按钮消失，部署不可用。
2. 项目 → 成员：只添加某成员为 viewer，另一个人访问该项目得到 404。
3. 团队与安全 → 审计日志：能看到刚才的建项目、部署、回滚、登录记录。

---

### 第 7 步：运维收尾（30 秒）

```bash
curl -s localhost:8000/metrics | Select-String "aif_containers_live|aif_traefik"
powershell -File .\scripts\rotate-traefik-log.ps1
powershell -File .\scripts\backup-db.ps1
```

讲解点：指标、日志轮转、数据库备份都是一条命令。

---

## 演示话术（30 秒版）

> 这是一个把"需求"直接变成"可访问软件"的工厂：需求进去，PRD、任务、代码、测试、镜像、部署、验证出来；每一步有状态、有日志、有 token 成本；上线后能看访问与质量评分，能一键回滚，能把应用复制给团队复用。整套东西跑在一台 Docker 主机上。

---

## 备用：纯命令行演示

```bash
# 1) 登录拿 token
curl -s -X POST localhost:8000/api/v1/auth/login -H "Content-Type: application/json" \
  -d '{"email":"demo@example.com","password":"..."}'

# 2) 触发生产（替换 project_id / agent_ids）
curl -s -X POST localhost:8000/api/v1/projects/<project_id>/production-runs \
  -H "Authorization: Bearer <token>" -H "X-Team-Id: <team_id>" \
  -H "Content-Type: application/json" \
  -d '{"requirement":"...","max_fix_rounds":1,"agent_ids":{...}}'

# 3) 轮询
curl -s localhost:8000/api/v1/production-runs/<run_id> -H "Authorization: Bearer <token>"
```
