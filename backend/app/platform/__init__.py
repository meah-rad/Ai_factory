"""跨模块能力（不属于任何单一模块的业务）。

包含：任务编排器（orchestrator）、模型路由（model router）、Skill 运行时。
允许依赖各模块的 service；各模块不得反向 import 本包（用 core.contracts 里的 Protocol 解耦）。
"""
