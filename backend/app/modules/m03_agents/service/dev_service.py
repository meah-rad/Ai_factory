"""M03 开发流水线服务（Day 12，ADR-028）。

一次运行固定四类 Agent：Planner → Architect → Coder → Tester，中间夹一个
**确定性测试**（`python -m unittest discover`，在沙箱里跑，真实退出码入库）。
测试失败就把失败输出交给 Coder 修，最多 `max_fix_rounds` 轮。

为什么测试由平台跑、而不是让 Tester Agent 调工具跑：
- 判定标准必须与模型无关，否则「Tester 说过了」不可复核；
- 测试命令与退出码要进 `test_exit_code`，前端与自检脚本能直接断言；
- Tester Agent 仍负责「读测试输出 + 代码 diff，给出缺陷归因与修复建议」。
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import (
    AgentDisabled,
    DevAgentMissing,
    DevRunActive,
    DevRunNotCancellable,
    DevRunNotFound,
    ValidationFailed,
)
from app.core.rbac import Principal, require_permission
from app.modules.m02_projects.repo import project_repo
from app.modules.m03_agents.repo import agent_repo, dev_repo
from app.modules.m03_agents.schemas.dev import DevRunCreateIn, DevRunOut, DevStepOut
from app.modules.m03_agents.service import dev_runner
from app.modules.m03_agents.service.workspace_port import get_workspace_port
from app.modules.m05_skills.service import skill_service

REQUIRED_ROLES = ("planner", "architect", "coder", "tester")
#: Coder 必须能写文件，否则「开发链路」只是聊天。
CODER_REQUIRED_TOOLS = ("read_file", "write_file", "list_dir")
MAX_REQUIREMENT_CHARS = 20000


def _team_id(principal: Principal) -> uuid.UUID:
    if principal.active_team_id is None:
        from app.core.errors import TeamRequired

        raise TeamRequired()
    return principal.active_team_id


def _snapshot(agent, version) -> dict[str, Any]:
    return {
        "id": str(agent.id),
        "name": agent.name,
        "role": agent.role,
        "version": version.version,
    }


async def _resolve_agents(
    session: AsyncSession,
    *,
    team_id: uuid.UUID,
    agent_ids: dict[str, uuid.UUID] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """返回 (role → Agent, role → AgentVersion)。

    缺角色、停用、Coder 缺工具都在扣费之前拒绝。
    """

    agents: dict[str, Any] = {}
    versions: dict[str, Any] = {}

    if agent_ids:
        unknown = [role for role in agent_ids if role not in REQUIRED_ROLES]
        if unknown:
            raise DevAgentMissing(
                f"agent_ids 只能包含 {', '.join(REQUIRED_ROLES)}",
                details={"unknown_roles": unknown},
            )
        for role, agent_id in agent_ids.items():
            agent = await agent_repo.get(session, agent_id=agent_id, team_id=team_id)
            if agent is None:
                raise DevAgentMissing(
                    f"指定的 {role} Agent 不存在",
                    details={"role": role, "agent_id": str(agent_id)},
                )
            agents[role] = agent
    else:
        for role in REQUIRED_ROLES:
            candidates = await agent_repo.list_for_team(
                session, team_id=team_id, role=role, enabled=True
            )
            if not candidates:
                raise DevAgentMissing(
                    f"团队里没有已启用的 {role} Agent",
                    details={
                        "role": role,
                        "hint": "在 Agent 页从内置模板创建并启用",
                    },
                )
            agents[role] = candidates[0]

    missing = [role for role in REQUIRED_ROLES if role not in agents]
    if missing:
        raise DevAgentMissing(
            "开发流水线需要 planner / architect / coder / tester 四类 Agent",
            details={"missing_roles": missing},
        )

    for role, agent in agents.items():
        if not agent.enabled:
            raise AgentDisabled(details={"role": role, "agent": agent.name})
        version = await agent_repo.get_version(
            session, agent_id=agent.id, version=agent.current_version
        )
        if version is None:
            raise DevAgentMissing(
                f"{agent.name} 的当前版本不存在",
                details={"role": role, "version": agent.current_version},
            )
        versions[role] = version

    missing_tools = [
        name for name in CODER_REQUIRED_TOOLS if name not in versions["coder"].tools
    ]
    if missing_tools:
        raise DevAgentMissing(
            f"Coder 缺少写文件所需的工具（{', '.join(missing_tools)}），"
            "开发流水线无法改动工作区；在「研发资源 → Agent 配置」里勾选后重试",
            details={"role": "coder", "missing_tools": missing_tools},
        )

    return agents, versions


async def create_dev_run(
    *, principal: Principal, session: AsyncSession, payload: DevRunCreateIn
) -> DevRunOut:
    require_permission(principal, "project:write")
    team_id = _team_id(principal)

    active = await dev_repo.list_runs(
        session, team_id=team_id, project_id=payload.project_id, limit=20
    )
    if any(run.status in ("pending", "running") for run in active):
        raise DevRunActive(details={"project_id": str(payload.project_id)})

    agents, versions = await _resolve_agents(
        session, team_id=team_id, agent_ids=payload.agent_ids
    )
    snapshot = {
        role: _snapshot(agents[role], versions[role]) for role in REQUIRED_ROLES
    }

    if payload.requirement_id is not None:
        requirement = await project_repo.get_requirement(
            session,
            requirement_id=payload.requirement_id,
            project_id=payload.project_id,
        )
        if requirement is None:
            raise ValidationFailed(
                "需求版本不存在",
                details={"requirement_id": str(payload.requirement_id)},
            )

    project_skills = await skill_service.resolve_project_skills(
        session, team_id=team_id, project_id=payload.project_id
    )
    skill_snapshot = [
        {
            "slug": item.slug,
            "name": item.name,
            "version": item.version,
            "checksum": item.checksum,
        }
        for item in project_skills
    ]
    base_commit = (
        await get_workspace_port().current_commit(session, principal, payload.project_id)
        if payload.incremental
        else None
    )

    run = await dev_repo.create_run(
        session,
        team_id=team_id,
        project_id=payload.project_id,
        requirement=payload.requirement.strip(),
        requirement_id=payload.requirement_id,
        base_commit=base_commit,
        skill_snapshot=skill_snapshot,
        incremental=payload.incremental,
        status="pending",
        stage="plan",
        round=0,
        max_fix_rounds=payload.max_fix_rounds,
        agent_snapshot=snapshot,
        created_by=principal.user_id,
    )
    # flush 之后还没 COMMIT：未显式赋值的可空列不在 __dict__ 里（server_default
    # 也不会回填），直接 model_validate 会报 Field required；`steps` 又是 selectin
    # 关系，flush 后访问等于在同步上下文里发起异步 IO（MissingGreenlet）。
    # 先提交、再显式构造响应，最后才排后台任务，避免后台读到未提交的行。
    await session.commit()
    await session.refresh(run)
    out = _run_out(run)
    dev_runner.schedule(run.id)
    return out


async def retry_dev_run(
    *, principal: Principal, session: AsyncSession, run_id: uuid.UUID
) -> DevRunOut:
    """用原运行的需求/Agent/增量参数新建一次运行；失败与取消可重试。"""
    require_permission(principal, "project:write")
    team_id = _team_id(principal)
    source = await dev_repo.get_run(session, run_id=run_id, team_id=team_id)
    if source is None:
        raise DevRunNotFound()
    if source.status not in ("failed", "cancelled"):
        raise ValidationFailed(
            "只有失败或已取消的开发运行可以重试",
            details={"status": source.status},
        )
    agent_ids = {
        role: uuid.UUID(str(item["id"]))
        for role, item in (source.agent_snapshot or {}).items()
        if item.get("id")
    }
    payload = DevRunCreateIn(
        project_id=source.project_id,
        requirement=source.requirement,
        requirement_id=source.requirement_id,
        incremental=source.incremental,
        max_fix_rounds=source.max_fix_rounds,
        agent_ids=agent_ids or None,
    )
    return await create_dev_run(principal=principal, session=session, payload=payload)


def _run_out(run, *, steps: list | None = None) -> DevRunOut:
    """显式逐字段构造，不让 Pydantic 去碰关系属性。

    `run.__dict__["steps"]` 只在已经 eager load 过时才存在；直接读 `run.steps`
    会在异步上下文里触发懒加载（MissingGreenlet）。
    """

    if steps is None:
        steps = [
            DevStepOut.model_validate(step) for step in run.__dict__.get("steps", [])
        ]

    return DevRunOut(
        id=run.id,
        team_id=run.team_id,
        project_id=run.project_id,
        requirement=run.requirement,
        requirement_id=getattr(run, "requirement_id", None),
        base_commit=getattr(run, "base_commit", None),
        skill_snapshot=getattr(run, "skill_snapshot", []) or [],
        incremental=bool(getattr(run, "incremental", False)),
        status=run.status,
        stage=run.stage,
        round=getattr(run, "round", 0) or 0,
        max_fix_rounds=getattr(run, "max_fix_rounds", 1) or 1,
        agent_snapshot=getattr(run, "agent_snapshot", {}) or {},
        output=getattr(run, "output", None),
        test_exit_code=getattr(run, "test_exit_code", None),
        total_tokens=getattr(run, "total_tokens", 0) or 0,
        error_code=getattr(run, "error_code", None),
        error_message=getattr(run, "error_message", None),
        started_at=getattr(run, "started_at", None),
        finished_at=getattr(run, "finished_at", None),
        created_at=run.created_at,
        steps=steps or [],
    )


async def list_dev_runs(
    *,
    principal: Principal,
    session: AsyncSession,
    project_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[DevRunOut]:
    require_permission(principal, "project:read")
    team_id = _team_id(principal)
    runs = await dev_repo.list_runs(
        session, team_id=team_id, project_id=project_id, limit=min(limit, 200)
    )
    return [_run_out(run) for run in runs]


async def get_dev_run(
    *, principal: Principal, session: AsyncSession, run_id: uuid.UUID
) -> DevRunOut:
    require_permission(principal, "project:read")
    team_id = _team_id(principal)
    run = await dev_repo.get_run(session, run_id=run_id, team_id=team_id)
    if run is None:
        raise DevRunNotFound()
    return _run_out(run)


async def cancel_dev_run(
    *, principal: Principal, session: AsyncSession, run_id: uuid.UUID
) -> DevRunOut:
    require_permission(principal, "project:write")
    team_id = _team_id(principal)
    run = await dev_repo.get_run(session, run_id=run_id, team_id=team_id)
    if run is None:
        raise DevRunNotFound()
    if run.status not in ("pending", "running"):
        raise DevRunNotCancellable(details={"status": run.status})

    await dev_repo.set_status(session, run_id=run.id, status="cancelled")
    await session.commit()
    refreshed = await dev_repo.get_run(session, run_id=run_id, team_id=team_id)
    assert refreshed is not None
    return _run_out(refreshed)
