# ADR-027：Agent 工具调用（文件 / 命令 / Git）

- 状态：已接受
- 日期：2026-12-04
- 关联：Day 11、ADR-013（沙箱白名单）、ADR-019（工作区）、ADR-022（Agent 版本）

## 背景

Day 11 要让 Coder Agent 真正读写项目文件、跑构建与测试命令、提交 Git，而不是只输出文本。
难点不在「调模型」，而在三件事：

1. **依赖方向**：`.importlinter` 明令 M03（Agent）不得依赖 M06（工作区）。工具天然横跨两者。
2. **安全边界**：工具能让模型写文件、执行命令，必须全部走已有的工作区路径校验与沙箱白名单。
3. **审计与预算**：每次工具调用花了多少钱、改了什么、跑了什么，事后必须能查；并且要防止
   模型在工具循环里无限往返。

## 决策

### 1. core 放协议，M06 提供实现，主程序装配

- `backend/app/core/tool_runtime.py` 只定义 `ToolContext`（团队 + 项目）、`ToolOutcome`、
  `ToolSpec`（OpenAI function schema）、注册表与 `execute_tool`。它不 import 任何业务模块。
- `backend/app/modules/m06_workspace/service/workspace_tools.py` 定义 7 个工具并注册：
  `read_file`、`write_file`、`list_dir`、`run_command`、`git_status`、`git_diff`、`git_commit`。
- `app.main` 的 lifespan 调 `register_workspace_tools()` —— 组合根同时认识两侧，M03/M06 互相不认识。
- M03 在创建/更新版本时用 `missing_tools()` 校验名字（未注册 → 422 `AGENT_TOOL_UNKNOWN`），
  执行时用 `specs_for()` 生成模型侧工具描述。

### 2. 工具只在项目工作区内执行

- 所有工具先 `_root(context)`：按 `project_id + team_id` 取项目，再取团队工作区根目录；
  项目不存在/归档/工作区未初始化分别复用 M02/M06 既有错误。
- 路径一律 `normalize_relative` + `resolve_in_workspace`；命令一律走沙箱 `/exec` 的白名单，
  环境变量只注入 `GIT_IDENTITY`。
- 带工具的 Agent 没有 `project_id` → 执行前直接 422 `AGENT_PROJECT_REQUIRED`，不浪费模型调用。

### 3. 工具循环有硬预算

- 最多 `AgentVersion.max_steps` 轮（每轮 = 一次模型响应 + 其中所有工具调用）。
- 超限 → 422 `AGENT_STEPS_EXCEEDED`，并把已发生的调用快照写进失败运行记录。
- `max_tokens` 是单次响应的上限，`max_steps` 是循环上限，两者独立。

### 4. 审计双写：结构化表 + 运行快照

- 每次工具调用写一行 `m03_agent_tool_calls`（run/team/step/tool/arguments/status/exit_code/
  duration_ms/output_preview/error_code），用于跨运行检索、统计与安全审计。
- 同一份快照也随 `run.output.tool_calls` 返回，列表接口一次给全，避免 N+1。
- 工具的可预期失败（路径越界、命令被拒、文件不存在）被 `execute_tool` 转成
  `ToolOutcome(ok=False, error_code=...)` 回给模型自行纠正，**不把整次运行判失败**。

### 5. 适配层按 OpenAI tools 协议扩展

- `ChatResult.tool_calls` + `chat(tools=...)`；只有 `finish_reason/内容` 的既有路径不变。
- 模型返回空正文但带 `tool_calls` 视为合法；两者都空才报 reasoning-only 错误。

## 被否方案

| 方案 | 否决原因 |
|---|---|
| M03 直接 import M06 的工具实现 | 违反已钉死的分层契约；Agent 会绑死在工作区上 |
| 工具注册表放 M06，M03 反向 import | 依赖方向倒置，未来换执行后端（容器/K8s）要改 Agent |
| 每个工具一个 HTTP 回调 | 多一层无收益的跳转，错误与超时语义更差 |
| 把工具调用只塞进 `run.output` 不建表 | 跨运行统计与审计要扫 JSONB，无法建索引，Day 24/26 会返工 |
| 超步数继续跑、只记日志 | 模型循环是最容易烧钱的故障模式，必须硬失败 |

## 后果

- 正面：Coder Agent 能真实改代码并跑命令；工具实现可替换（改 M06 不动 M03）；审计可按
  run/team/时间检索；路径与命令安全复用既有防线，没有新开攻击面。
- 负面：多一张表和一次额外写事务；工具循环的 token 成本高于单轮，需要 UI 明示 `max_steps`；
  工具的 `output_preview` 截断到 2000 字符，排障时可能要看工作区原文。
- 迁移：`0010_create_m03_agent_tool_calls.py`；旧 Agent 的 `tools` 默认空，行为不变。
