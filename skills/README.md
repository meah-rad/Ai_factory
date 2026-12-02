# skills/ — Skill 规范与示例

Skill = 一份可移植的领域知识包，让 Agent 懂「这个团队/这类项目」的规矩。

## 文件规范（兼容常见 `SKILL.md` 结构）

```
skills/
└── fastapi-crud/
    ├── SKILL.md          # 必需：YAML front-matter + 正文指令
    ├── templates/        # 可选：代码模板
    └── references/       # 可选：参考文档
```

`SKILL.md` 头部：

```markdown
---
key: fastapi-crud
name: FastAPI CRUD 规范
version: 1.2.0
category: backend
description: 本团队 FastAPI 项目的分层、命名与测试要求
tags: [python, fastapi, sqlalchemy]
---

## 什么时候用

...

## 必须遵守

1. 路由层只做协议转换 ...
```

## 三条规则

1. **版本不可变**：编辑 Skill = 生成新版本，旧版本永久可查（`m05_skill_versions`）。
2. **项目绑定到版本 ID**，不是绑到 skill —— 否则「昨天能跑，今天换个 Skill 就崩」无法复现。
3. **显式绑定**：不自动把所有 Skill 塞给 Agent（会互相冲突、浪费 token）。

## 待落地

- [ ] Day 10：解析器 + 前端编辑器
- [ ] Day 12：至少 2 个真实示例（`fastapi-crud`、`nextjs-admin-ui`）
- [ ] Day 22：模板与 Skill 的关联

> 现在（Day 1）本目录为空。
