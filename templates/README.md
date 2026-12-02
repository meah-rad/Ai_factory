# templates/ — 三个内置软件模板

| key | 名称 | 场景 | 交付形态 |
|---|---|---|---|
| `crud-admin` | CRUD 管理系统 | 客户/订单/档案等信息管理 | Next.js 前端 + FastAPI 后端 + PostgreSQL |
| `data-insight` | 数据分析系统 | CSV 上传、查询、图表 | 同上 + pandas/图表组件 |
| `internal-tool` | 内部工具 | 小工具、审批、批处理 | 更薄的单页 + API |

## 模板目录形态

```
templates/
└── crud-admin/
    ├── template.yaml     # 元数据：技术栈、默认 Skill、变量占位
    ├── skeleton/         # 可直接跑通的初始代码
    └── seed/             # 示例数据与示例需求
```

`template.yaml` 允许变量：

```yaml
key: crud-admin
name: CRUD 管理系统
variables:
  - key: entity_name      # 用户填的实体名，如「客户」
    prompt: 要管理什么数据？
    default: 客户
skills: [fastapi-crud, nextjs-admin-ui]
```

## 要求

- 模板骨架**必须开箱可运行**：`docker compose up` 后能打开页面看到列表页，
  而不是"请先实现 XXX"。
- 模板不是把 Agent 该干的活提前干完 —— 骨架给约定，业务逻辑仍由 Agent 生成。

## 待落地

- [ ] Day 22：三模板 + 实例化流程（复制仓库 → 替换变量 → 建项目记录）
- [ ] Day 25：模板 + 已有项目增量迭代

> 现在（Day 1）本目录为空。
