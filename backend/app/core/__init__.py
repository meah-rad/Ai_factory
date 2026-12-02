"""跨模块基础设施（配置、DB、Redis、日志、安全、错误）。

规则（ARCHITECTURE.md §4.2）：core 是依赖树的叶子 —— 本包不得 import
`app.modules.*` 或 `app.platform.*`。
"""
