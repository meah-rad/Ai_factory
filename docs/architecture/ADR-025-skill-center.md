# ADR-025：Skill 中心 —— 把 SKILL.md 变成可版本化的注入单元

- **状态**：已采纳（Day 10）
- **日期**：2026-12-04
- **相关文件**：`backend/app/modules/m05_skills/service/skill_parser.py`、`service/skill_service.py`、`models/skill.py`、`api/skills.py`、`backend/app/modules/m03_agents/service/agent_service.py`、`alembic/versions/0009_create_m05_skills.py`、`frontend/app/[locale]/settings/skills/page.tsx`

---

## 1. 问题

Day 7 的 Agent 已经有一个 `skills: string[]` 字段，但 To Do 只写「要做 Skill 中心」，没有回答三个关键问题：

1. **Skill 的边界是什么**：一段 prompt？一个可执行插件？还是「领域规范 + 参考资料」的打包？
2. **怎么保证可复现**：Agent 跑出坏结果时，必须能回答「当时用的是哪一版 Skill 的哪段文字」，否则调 prompt 就是碰运气。
3. **绑定在哪里**：绑在 Agent 上、项目上，还是运行时临时传？

如果只把 skill 当成一段自由文本拼进 system prompt，这三条一个都满足不了：改一次内容历史就没了，Agent 也说不清自己加载了什么。

## 2. 决策

### 2.1 SKILL.md 是唯一真相，front-matter 是元数据

一个 Skill = 一份 `SKILL.md`：`---` 包裹的 YAML front-matter（`key/name/version/category/description/tags/tools`）+ 正文（注入给模型的领域规范）。

- `key` 是稳定标识（`^[a-z][a-z0-9-]{1,63}$`），Agent 绑定用它；`name` 是展示名，可改。
- `version` 是 **semver**（`MAJOR.MINOR.PATCH`，允许 pre-release），由作者在文件里写；平台另存一个单调递增的**整数版本号**用于排序与不可变定位。
- `checksum = sha256(原文)`：内容是否变化的唯一判据，也是「同一内容不许重复发布」的依据。
- 正文是**原文**，不做模板渲染：`${...}` 之类的占位会让「注入了什么」取决于运行时变量，审计就失效了。

解析器在 `skill_parser.py`，纯函数、无数据库依赖，方便单测与在导入接口之外复用（`POST /skills/validate`）。

### 2.2 版本不可变：整数版本只增，semver 不重复

- 每次发布内容都追加一行 `m05_skill_versions`（`version = max + 1`），`content/manifest/checksum` 落库后不再修改。
- 同一 Skill 下 **semver 不能重复**（改内容必须升 semver，否则历史上有两个「1.1.0」无法区分）；
  **checksum 也不能重复**（重复发布没有审计价值，只会让版本号虚高）。
- 两种冲突都回 409 `SKILL_VERSION_CONFLICT`，`details.reason` 区分 `semver_reused` / `same_content`。
- 没有「编辑版本」接口，只有 `POST /skills/{id}/versions` —— 用接口形状强制不可变，而不是靠文档约定。

### 2.3 表设计：不做 `name_i18n`，不做软删除

MODULES 原计划给 M05 加了 `name_i18n/description_i18n` 与 `deleted_at`，Day 10 实现时**去掉了**：

- **i18n**：Skill 的作者文案（name/description）与 Agent 的 prompt 一样，属于**内容而不是界面**。界面文案要三语（ADR-015 讲的是 UI 与生成应用），领域规范正文强行多语言反而会让「同一 key 的不同语言版本算不算同一版本」变得无法回答。V1.0 保持单语内容，需要多语言时用不同 key。
- **软删除**：删除会让已绑定的 Agent 悬空。Skill 的正确生命周期是**停用**——`enabled=false` 保留历史、可随时恢复，也保证运行记录里的 slug 永远可解析。

`m05_project_skills`（项目级绑定）也推迟：Day 10 的验收是「Agent 能按配置加载 Skill」，先把 Agent 绑定做扎实；项目绑定涉及「项目覆盖 Agent 默认」的优先级规则，留到有真实需求时再加，避免两套绑定语义打架。

### 2.4 绑定在 Agent 版本上，执行时快照

- `m03_agent_versions.skills` 存 slug 列表；改绑 = 行为字段变化 = 自动追加新版本（ADR-022 的既有规则）。
- 创建/更新时校验 slug 全部存在（`assert_bindable`），不存在 → 422 `VALIDATION_FAILED` 且 `details.missing_skills` 指明缺哪个；绑定时就失败，比运行时才发现好。
- 执行时再解析一次：**缺失 → fail-closed**（409 `SKILL_UNAVAILABLE`），**停用 → 跳过**（不注入，但在结果里标明 `enabled=false, injected=false`）。
  两者语义不同：缺失说明数据不一致，停用是用户的明确意图。
- 运行行 `m03_agent_runs.input.skills` 存快照（slug/name/version/semver/enabled/injected/checksum），`RunOut.skills` 原样返回。事后改 Skill 不影响历史解释。

### 2.5 注入位置与预算

注入顺序：`Agent.system_prompt` → `## 已加载的 Skill` 段（每个 Skill 带 name/version 标题）→ `output_schema` 的输出要求。

- Skill 放在 schema 要求**之前**：schema 是「怎么输出」，Skill 是「按什么规范思考」，后者属于上下文。
- 总预算 `MAX_AGENT_SKILL_CHARS = 16000` **字符**（不是 token）：不同模型的 tokenizer 不同，字符数可以在 API 层、UI 预览与运行前三处用同一把尺子；超限 → 422 `SKILL_PROMPT_TOO_LARGE`（绑定时）与 409 同名错误（运行时），提示拆分或停用部分 Skill。
- `POST /skills/preview` 返回渲染后的完整 prompt 与字符数，让用户在绑定前就看到「到底会注入什么」，不用先跑一次模型。

### 2.6 团队隔离与幂等导入

- 所有查询都带 `team_id`；跨团队按 404 `SKILL_NOT_FOUND` 处理（与 Agent/项目一致，不泄露存在性）。
- 同一份 SKILL.md 在不同团队可以各自导入（slug 只在团队内唯一）。
- 导入同团队**已存在的 key + 相同 checksum** → 409（告诉用户「内容没变」），而不是静默成功；要发布新内容请走版本接口。

## 3. 被否方案

| 方案 | 否决理由 |
|---|---|
| Skill 存成一段自由文本（只有 content） | 无法回答「上次跑的是哪一版」，也无法区分「改错字」与「改规范」 |
| 每次执行都读最新版本 | 不可复现：昨天成功的 run 今天无法用同样输入重放；且违反了 ADR-022 的版本锁定原则 |
| 项目级绑定优先于 Agent 绑定（V1.0 就做） | 两套绑定需要明确的优先级/继承规则，Day 10 没有真实用例；先做 Agent 绑定，避免过度设计 |
| 用文件名当 key、目录当分类 | 导入来源多样（上传/API/未来的 Git 同步），文件名不可靠；front-matter 显式声明更稳 |
| 把 Skill 做成可执行插件（带 Python 入口） | 这是 Day 11 工具调用的范畴；Skill 是「知识/规范」，执行能力属于工具，混在一起会重演 prompt 注入风险 |
| 删除 Skill（软删/硬删） | 绑定悬空 + 历史 run 无法解释；停用已覆盖「不想再用」的场景 |

## 4. 后果

**正面**

- Agent 行为可解释：每次 run 都能列出实际注入的 Skill 版本与 checksum。
- 内容变更强制走新版本，`check-skills.ps1` 用真实模型验证「同一个 Agent，绑定 Skill 后输出形态改变」（正文要求首行输出 `SKILL-OK`）。
- 解析器与数据库解耦，`/skills/validate` 让作者在导入前就能发现 front-matter 问题。

**代价 / 已知限制**

- 没有项目级绑定与 Skill 间依赖（一个 Skill 引用另一个 Skill），需要时再加。
- 16000 字符是经验值，超长规范需要拆成多个 Skill；V1.0 不做自动摘要。
- Skill 内容不做安全扫描：它能影响模型行为，但不会执行代码；真正的执行边界在 Day 11 的工具白名单。
- 版本号由作者写 semver，平台只能保证「不重复」，不能保证「语义正确升版」。
