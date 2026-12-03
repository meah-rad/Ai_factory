"""`/api/v1` 路由装配。

新增模块时在这里注册，并且只注册该模块的 `api` 包（不是 service/repo）：

    from app.modules.m01_identity.api import router as identity_router
    api_router.include_router(identity_router, prefix="/auth")
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api import health
from app.modules.m01_users.api import auth as m01_auth
from app.modules.m01_users.api import i18n as m01_i18n
from app.modules.m01_users.api import teams as m01_teams
from app.modules.m02_projects.api import projects as m02_projects
from app.modules.m06_workspace.api import workspace as m06_workspace

api_router = APIRouter(prefix="/api/v1")

# ---- 系统 ----
api_router.include_router(health.router)
# 语言注册表：Day 2 交付，前端路由/切换器/词典校验都依赖它
api_router.include_router(m01_i18n.router)
# Day 3：M01 认证与团队
api_router.include_router(m01_auth.router)
api_router.include_router(m01_teams.router)
# Day 4：M02 项目管理中心
api_router.include_router(m02_projects.router)
# Day 5：M06 开发工作区（文件树 / 读写 / Git / 沙箱命令）
api_router.include_router(m06_workspace.router)

# ---- 业务模块（按 Day 顺序逐个接入）----
# Day 3 : M01 用户与组织（/auth、/teams）
# Day 4 : M02 项目（已完成 -> 见上方 include）
# Day 5 : M06 工作区（已完成 -> 见上方 include）
# Day 7 : M03 Agent / M04 模型
# Day 10: M05 Skill
# Day 14: M07 测试
# Day 16: M08 发布
# Day 17: M09 运行
# Day 23: M10 模板与市场
# Day 24: M11 使用分析
