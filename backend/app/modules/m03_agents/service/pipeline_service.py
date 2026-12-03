"""M03 流水线服务（Day 8）：把多个 Agent 串成一条可追踪的链。

V1.0 的编排刻意做得小而硬：
- **线性链**，步骤顺序由调用方给定（或按角色模板生成）；
- 绑定的是**具体 Agent**，创建时把 agent 的名称/角色/版本/模型快照进步骤行 ——
  之后改 Agent 不影响这条流水线在跑什么，也让历史记录永远可解释；
- 不引入 DAG（Day 9 的编排引擎负责），因为「先证明四个 Agent 能接力」比
  「先建一个能表达任意依赖的引擎」更容易验收。
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session_factory, transaction
from app.core.errors import (
    AgentDisabled,
    PipelineInvalidState,
    PipelineNotFound,
    PipelineRoleMissing,
    TeamRequired,
    ValidationFailed,
)
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m03_agents.models.pipeline import Pipeline
from app.modules.m03_agents.repo import agent_repo, pipeline_repo
from app.modules.m03_agents.schemas.pipeline import (
    PIPELINE_ROLES,
    PipelineCreateIn,
    PipelineFromTemplateIn,
    PipelineListOut,
    PipelineOut,
    PipelineStepOut,
)
from app.modules.m03_agents.service import pipeline_runner


def _active_team(principal: Principal) -> uuid.UUID:
    team_id = principal.active_team_id
    if team_id is None:
        raise TeamRequired()
    return team_id


def _to_out(pipeline: Pipeline) -> PipelineOut:
    steps = [
        PipelineStepOut.model_validate(step) for step in sorted(pipeline.steps, key=lambda s: s.seq)
    ]
    out = PipelineOut.model_validate(
        {
            **{c.name: getattr(pipeline, c.name) for c in pipeline.__table__.columns},
            "steps": steps,
            "total_tokens": sum(step.total_tokens for step in pipeline.steps),
        }
    )
    return out


async def _assert_agent_usable(session: AsyncSession, *, team_id: uuid.UUID, agent_id: uuid.UUID) -> object:
    agent = await agent_repo.get(session, agent_id=agent_id, team_id=team_id)
    if agent is None:
        from app.core.errors import AgentNotFound

        raise AgentNotFound("流水线引用的 Agent 不存在", details={"agent_id": str(agent_id)})
    if not agent.enabled:
        raise AgentDisabled(f"Agent「{agent.name}」已停用", details={"agent_id": str(agent_id)})
    if agent.provider_id is None:
        from app.core.errors import AgentProviderMissing

        raise AgentProviderMissing(
            f"Agent「{agent.name}」未绑定模型供应商",
            details={"agent_id": str(agent_id)},
        )
    return agent


def _snapshot(agent: object) -> dict[str, object]:
    # agent 是 Agent 实例；这里用 duck typing 是为了不让 service 依赖 ORM 类型注解，
    # import-linter 允许 m03 service 依赖 m03 models，但显式窄化更安全。
    return {
        "agent_id": agent.id,  # type: ignore[attr-defined]
        "agent_name": agent.name,  # type: ignore[attr-defined]
        "role": agent.role,  # type: ignore[attr-defined]
        "agent_version": agent.current_version,  # type: ignore[attr-defined]
        "model": agent.model,  # type: ignore[attr-defined]
    }


async def list_pipelines(
    *,
    principal: Principal,
    status: str | None = None,
    limit: int = 50,
    session: AsyncSession | None = None,
) -> PipelineListOut:
    team_id = principal.active_team_id
    if team_id is None:
        return PipelineListOut(items=[])
    async with _session(session) as s:
        rows = await pipeline_repo.list_for_team(s, team_id=team_id, status=status, limit=limit)
        return PipelineListOut(items=[_to_out(row) for row in rows])


async def get_pipeline(*, principal: Principal, pipeline_id: uuid.UUID) -> PipelineOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        pipeline = await pipeline_repo.get(session, pipeline_id=pipeline_id, team_id=team_id)
        if pipeline is None:
            raise PipelineNotFound(details={"pipeline_id": str(pipeline_id)})
        return _to_out(pipeline)


async def create_pipeline(*, principal: Principal, payload: PipelineCreateIn) -> PipelineOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)
    if len({step.agent_id for step in payload.steps}) != len(payload.steps):
        raise ValidationFailed("同一个 Agent 不能出现在流水线的两个步骤里")

    async with get_session_factory()() as session:
        steps = []
        used: set[uuid.UUID] = set()
        for seq, item in enumerate(payload.steps, start=1):
            if item.agent_id in used:
                raise ValidationFailed("同一个 Agent 不能出现在流水线的两个步骤里")
            used.add(item.agent_id)
            agent = await _assert_agent_usable(session, team_id=team_id, agent_id=item.agent_id)
            steps.append({"seq": seq, **_snapshot(agent)})

    async with transaction() as session:
        pipeline = await pipeline_repo.create(
            session,
            team_id=team_id,
            project_id=payload.project_id,
            name=payload.name or "未命名流水线",
            input_text=payload.input,
            max_attempts=payload.max_attempts,
            created_by=principal.user_id,
            steps=steps,
        )
        pipeline_id = pipeline.id
        out = _to_out(pipeline)

    pipeline_runner.schedule(pipeline_id)
    return out


async def create_from_template(
    *, principal: Principal, payload: PipelineFromTemplateIn
) -> PipelineOut:
    """按角色组链：planner → architect → coder → tester。

    只取每个角色「第一个启用的 Agent」（按创建时间）。缺角色直接报 409 并列出缺哪些，
    而不是悄悄跳过 —— 少一个 Tester 的流水线看起来成功了，实际没有测试环节。
    """

    team_id = _active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)

    async with get_session_factory()() as session:
        agents = await agent_repo.list_for_team(session, team_id=team_id)
        by_role: dict[str, list[object]] = {}
        for agent in agents:
            if agent.enabled and agent.provider_id is not None:
                by_role.setdefault(agent.role, []).append(agent)

        missing = [role for role in PIPELINE_ROLES if not by_role.get(role)]
        if missing:
            raise PipelineRoleMissing(
                f"团队缺少这些角色的可用 Agent：{', '.join(missing)}",
                details={"missing": missing, "required": list(PIPELINE_ROLES)},
            )

        steps = [
            {"seq": seq, **_snapshot(by_role[role][0])}
            for seq, role in enumerate(PIPELINE_ROLES, start=1)
        ]

    async with transaction() as session:
        pipeline = await pipeline_repo.create(
            session,
            team_id=team_id,
            project_id=payload.project_id,
            name=payload.name or "四角色流水线",
            input_text=payload.input,
            max_attempts=payload.max_attempts,
            created_by=principal.user_id,
            steps=steps,
        )
        pipeline_id = pipeline.id
        out = _to_out(pipeline)

    pipeline_runner.schedule(pipeline_id)
    return out


async def cancel_pipeline(*, principal: Principal, pipeline_id: uuid.UUID) -> PipelineOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)

    async with transaction() as session:
        pipeline = await pipeline_repo.get(session, pipeline_id=pipeline_id, team_id=team_id)
        if pipeline is None:
            raise PipelineNotFound(details={"pipeline_id": str(pipeline_id)})
        if pipeline.status not in ("pending", "running"):
            raise PipelineInvalidState(
                "只有运行中或等待中的流水线可以取消",
                details={"status": pipeline.status},
            )
        await pipeline_repo.set_status(session, pipeline_id=pipeline_id, status="cancelled", finished=True)

    async with get_session_factory()() as session:
        pipeline = await pipeline_repo.get(session, pipeline_id=pipeline_id, team_id=team_id)
        assert pipeline is not None
        return _to_out(pipeline)


class _session:
    """让 service 既能在已有 session 里跑（测试/组合），也能自己开。

    只在 `list_pipelines` 里需要；写路径一律用 `transaction()`。
    """

    def __init__(self, session: AsyncSession | None) -> None:
        self._existing = session

    async def __aenter__(self) -> AsyncSession:
        if self._existing is not None:
            return self._existing
        self._ctx = get_session_factory()()
        return await self._ctx.__aenter__()

    async def __aexit__(self, *args: object) -> None:
        if self._existing is not None:
            return None
        return await self._ctx.__aexit__(*args)

