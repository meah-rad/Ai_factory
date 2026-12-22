"""`/api/v1` 路由装配。

新增模块时在这里注册，并且只注册该模块的 `api` 包（不是 service/repo）：

    from app.modules.m01_identity.api import router as identity_router
    api_router.include_router(identity_router, prefix="/auth")
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api import console, health
from app.modules.m01_users.api import auth as m01_auth
from app.modules.m01_users.api import audit as m01_audit
from app.modules.m01_users.api import i18n as m01_i18n
from app.modules.m01_users.api import teams as m01_teams
from app.modules.m02_projects.api import projects as m02_projects
from app.modules.m04_models.api import providers as m04_providers
from app.modules.m05_skills.api import skills as m05_skills
from app.modules.m03_agents.api import agents as m03_agents
from app.modules.m03_agents.api import dev as m03_dev
from app.modules.m03_agents.api import graphs as m03_graphs
from app.modules.m06_workspace.api import workspace as m06_workspace
from app.modules.m07_test_center.api import tests as m07_tests
from app.modules.m08_release.api import deploy as m08_deploy
from app.modules.m08_release.api import release as m08_release
from app.modules.m09_runtime.api import runtime as m09_runtime
from app.modules.m10_market.api import market as m10_market
from app.modules.m10_market.api import templates as m10_templates
from app.modules.m11_analytics.api import analytics as m11_analytics
from app.modules.m12_production.api import production as m12_production

api_router = APIRouter(prefix="/api/v1")

# ---- 系统 ----
api_router.include_router(health.router)
api_router.include_router(console.router)
# 语言注册表：Day 2 交付，前端路由/切换器/词典校验都依赖它
api_router.include_router(m01_i18n.router)
# Day 3：M01 认证与团队
api_router.include_router(m01_auth.router)
api_router.include_router(m01_teams.router)
# Day 26：M01 审计日志（team:manage）
api_router.include_router(m01_audit.router)
# Day 4：M02 项目管理中心
api_router.include_router(m02_projects.router)
# Day 5：M06 开发工作区（文件树 / 读写 / Git / 沙箱命令）
api_router.include_router(m06_workspace.router)
# Day 6：M04 模型接入（供应商 CRUD / 连接测试 / 对话 / 用量）
api_router.include_router(m03_agents.router)
api_router.include_router(m03_graphs.router)
api_router.include_router(m03_dev.router)
api_router.include_router(m04_providers.router)
# Day 10：M05 Skill 中心（SKILL.md 导入 / 不可变版本 / 绑定预览）
api_router.include_router(m05_skills.router)
# Day 14：M07 测试中心（运行历史 / 用例归因 / 通过率趋势）
api_router.include_router(m07_tests.router)
# Day 15：M08 发布中心（Dockerfile 预览 / 镜像构建 / 构建日志）
api_router.include_router(m08_release.router)

# ---- 业务模块（按 Day 顺序逐个接入）----
# Day 3 : M01 用户与组织（/auth、/teams）
# Day 4 : M02 项目（已完成 -> 见上方 include）
# Day 5 : M06 工作区（已完成 -> 见上方 include）
# Day 7 : M03 Agent（M04 模型已完成 -> 见上方 include）
# Day 10: M05 Skill
# Day 14: M07 测试
# Day 16：M08 应用部署（Traefik 路由 / 容器启停 / 版本记录）
api_router.include_router(m08_deploy.router)
# Day 17：M09 运行管理（容器状态 / 采样 / 日志 / 重启）
api_router.include_router(m09_runtime.router)
# Day 17：M11 使用分析（access.log 采集 / 汇总 / 评分卡）
api_router.include_router(m11_analytics.router)
# Day 19：M12 完整生产流水线（需求 → PRD → 开发 → 测试 → 构建 → 部署 → 验证）
api_router.include_router(m12_production.router)
# Day 22：M10 模板中心（内置模板 / 团队模板 / 实例化 / 套用 / 复制）
api_router.include_router(m10_templates.router)
# Day 23：M10 应用市场（上架 / 下架 / 搜索 / 复制 / 团队共享）
api_router.include_router(m10_market.router)
# Day 24: M11 使用分析扩展
