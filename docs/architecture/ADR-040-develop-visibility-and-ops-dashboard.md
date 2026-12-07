# ADR-040：开发过程可视化、运营看板与项目级 Skill 复用

- 状态：已接受（Day 24 / Day 25）
- 日期：2026-12-07
- 相关：ADR-016（使用分析）、ADR-018（项目需求栈）、ADR-036（团队权限与项目成员）、ADR-037（成本快照）

## 背景

Day 24 要求同时交付两件事：用户能看懂「AI 正在做什么、为什么失败」，也能看到「本周多少人访问、
消耗多少资源、这个项目值不值得继续做」。Day 25 要求项目级 Skill 绑定、版本记录、需求修改与
基于已有代码的增量开发。三者都落在同一组数据上：开发运行（M03）、团队/项目分析（M11）、
Skill 解析（M05）。

## 决策

### 1. 开发过程可视化复用 M03 的时间线，不新建独立页

- `DevStep` 记录每步真实 `started_at` / `finished_at`，保留原有 `latency_ms` 作为模型耗时；
- `DevRun` 增加 `requirement_id`、`base_commit`、`skill_snapshot`、`incremental`，历史运行可解释；
- 前端在 `/projects/{id}/develop` 显示当前 stage、当前 Agent、总耗时、总 Token、每步耗时与错误，
  不引入第二套执行视图。

### 2. 运营看板由 M11 计算，M10 市场只做展示

- `GET /analytics/overview?range=24h|7d|30d` 返回团队全部应用（无流量也列出）、汇总 PV/UV/成本、
  每个应用的因子分解、资源、成本与建议；
- 评分在查询时按区间用 `score_for` 计算，不新增分数表，避免历史区间被固定；
- 建议规则：A 保持投入；B 优化留存/深度；C 先查错误率与使用深度；D 考虑收缩、归档或停止；
- CSV 导出复用同一份 `overview` 数据，字段不含 `ip_hash` / `session_id`，仅 `analytics:export`。

### 3. 项目 Skill 绑定是「启用/锁版本」，不是复制

- 新表 `m05_project_skills`（project_id + skill_id 唯一）只存绑定、`pinned_version`、`enabled`；
- 解析时以 `pinned_version` 优先，否则用当前版本；被停用的 Skill 不参与；
- 开发运行开始时把解析结果写入 `DevRun.skill_snapshot`，Skill 升级不改变历史运行；
- 权限复用项目 ACL：读 `project:read`，写 `project:write`，跨团队 404。

### 4. 增量开发只读「工作区快照」，不另建代码副本

- `DevRun.incremental=true` 时读取工作区文本文件（最多 20 个、单文件 100 KB、总量 12000 字符，
  跳过 `.git`），与项目 Skill 一起前置到 plan/design/code/fix/tester prompt；
- `base_commit` 记录起点；需求修改继续走 M02 的「追加版本」接口，不覆盖旧需求；
- 增量运行仍然走完整测试与部署链路，不引入「只改文件不验证」的捷径。

## 后果

- 开发运行与运营看板共享项目维度，前端两个页面独立打开、互不阻塞；
- M10 不依赖 M11，M03 不依赖 M11；M11 可被后续成本/验收视图复用；
- 历史运行可解释：Agent 名称、Skill 版本、起点 commit、每步耗时都留在快照里；
- 已知限制：`overview` 对每个项目实时算分，项目数量很大时需要缓存或预聚合（Day 28 处理）；
  CSV 为全量导出，暂不分页。
