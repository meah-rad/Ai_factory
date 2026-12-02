# agents/ — 内置 Agent 的 Prompt 与运行配置

这里放的是**数据**（Prompt、工具清单、预算），不是代码。代码在
`backend/app/modules/m03_agents/`。

## 约定

每个 Agent 一个目录：

```
agents/
└── planner/
    ├── agent.yaml        # 元数据：role / model / tools / skills / budget
    └── prompt.md         # 系统提示词（支持 {{project_tech_stack}} 等变量）
```

`agent.yaml` 示例：

```yaml
key: planner
name: 需求分析师
role: planner
model_ref: default-reasoning   # 指向 M04 的模型别名，不写死具体模型
temperature: 0.2
max_steps: 10
tools: []
output_schema: prd.v1          # 结构化输出，后端强校验
```

## 四类内置 Agent（Day 8 落地）

| key | 职责 | 输出 |
|---|---|---|
| `planner` | 需求 → PRD | 功能点、角色、数据实体、验收标准 |
| `architect` | PRD → 技术方案 | 技术栈、目录结构、数据模型、接口清单 |
| `coder` | 子任务 → 代码变更 | 文件级 patch |
| `tester` | 代码 → 测试结果与归因 | 通过/失败、失败原因、修复建议 |

## 两条纪律

1. **Prompt 与代码分离**：改 Prompt 不算改代码，不需要重新构建镜像，但**必须走版本管理**。
2. **输出结构化**：每个 Agent 都声明 `output_schema`，后端用 Pydantic 强校验；
   解析失败视为该步骤失败并重试，不做「尽力猜测」。

> 现在（Day 1）本目录为空。Prompt 在 Day 7–8 才会写入 —— 在没有验证过模型实际输出之前
> 写 Prompt，只会写出一堆看起来专业但跑不通的文本。
