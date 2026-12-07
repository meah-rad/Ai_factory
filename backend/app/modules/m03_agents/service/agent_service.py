"""M03 服务层：Agent 定义、不可变版本、单轮执行。

三条不变式
----------
1. **行为变更必须产生新版本**：`system_prompt / tools / skills / 采样参数` 的任何改动都追加
   `m03_agent_versions` 一行，并把 `current_version` 指向它；旧版本永不修改。
2. **执行时锁定版本**：运行时只在内存里用"加载到的那个版本"，并把版本号写进运行记录；
   执行过程中别人改 Agent 不影响本次结果。
3. **成败都记运行记录**：包括上游报错（token 记 0 并带错误码），否则 Day 21 的成本统计会漏账。
"""

from __future__ import annotations

import json
import re
import time
import uuid
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.core.db import get_session_factory, transaction
from app.core.errors import (
    AgentDisabled,
    AgentNameExists,
    AgentNotFound,
    AgentOutputInvalid,
    AgentProjectRequired,
    AgentProviderMissing,
    AgentStepsExceeded,
    AgentToolUnknown,
    ModelProviderError,
    ModelProviderNotFound,
    TeamRequired,
    ValidationFailed,
)
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.core.tool_runtime import (
    ToolContext,
    ToolOutcome,
    available_tool_names,
    execute_tool,
    missing_tools,
    specs_for,
)
from app.modules.m03_agents.models.agent import Agent, AgentRun, AgentVersion
from app.modules.m03_agents.repo import agent_repo
from app.modules.m03_agents.schemas.agent import (
    AgentCreateIn,
    AgentListOut,
    AgentOut,
    AgentPatchIn,
    AgentVersionOut,
    RunIn,
    RunListOut,
    RunOut,
    RunSkillOut,
    RunToolOut,
    ToolOut,
)
from app.modules.m04_models.repo import provider_repo
from app.modules.m04_models.service import provider_service
from app.modules.m05_skills.service import skill_service

BEHAVIOR_FIELDS = (
    "system_prompt",
    "output_schema",
    "temperature",
    "max_tokens",
    "max_steps",
    "skills",
    "tools",
)

_JSON_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


def _active_team(principal: Principal) -> uuid.UUID:
    team_id = principal.active_team_id
    if team_id is None:
        raise TeamRequired()
    return team_id


def _version_out(version: AgentVersion) -> AgentVersionOut:
    return AgentVersionOut(
        version=version.version,
        system_prompt=version.system_prompt,
        output_schema=version.output_schema,
        temperature=version.temperature,
        max_tokens=version.max_tokens,
        max_steps=version.max_steps,
        skills=list(version.skills),
        tools=list(version.tools),
        created_at=version.created_at,
    )


def _current_version_obj(agent: Agent) -> AgentVersion:
    for item in agent.versions:
        if item.version == agent.current_version:
            return item
    raise ValidationFailed(
        "Agent 的当前版本不存在（数据不一致）",
        details={"agent_id": str(agent.id), "current_version": agent.current_version},
    )


def _agent_out(agent: Agent) -> AgentOut:
    return AgentOut(
        id=agent.id,
        team_id=agent.team_id,
        name=agent.name,
        role=agent.role,
        description=agent.description,
        provider_id=agent.provider_id,
        model=agent.model,
        current_version=agent.current_version,
        enabled=agent.enabled,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
        version=_version_out(_current_version_obj(agent)),
    )


def _version_fields(payload: AgentCreateIn | AgentPatchIn, base: dict[str, Any] | None = None) -> dict[str, Any]:
    """把请求里的行为字段叠加到 `base`（当前版本）上，只取真正有值的键。"""
    merged: dict[str, Any] = dict(base or {})
    for name in BEHAVIOR_FIELDS:
        value = getattr(payload, name, None)
        if value is None:
            continue
        if name in ("skills", "tools"):
            seen: list[str] = []
            for item in value:
                cleaned = item.strip()
                if cleaned and cleaned not in seen:
                    seen.append(cleaned)
            merged[name] = seen
        else:
            merged[name] = value
    return merged


async def _assert_provider(session: Any, *, team_id: uuid.UUID, provider_id: uuid.UUID) -> None:
    provider = await provider_repo.get(session, provider_id=provider_id, team_id=team_id)
    if provider is None:
        raise ModelProviderNotFound(details={"provider_id": str(provider_id)})


# ------------------------------ 定义 ------------------------------


def _assert_tools(names: list[str]) -> None:
    """工具名必须是平台已注册的；写错名字在保存时就报 422，而不是执行时才发现。"""
    missing = missing_tools(list(names))
    if missing:
        raise AgentToolUnknown(details={"missing_tools": missing})


async def list_agents(
    *, principal: Principal, role: str | None = None, enabled: bool | None = None
) -> AgentListOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        agents = await agent_repo.list_for_team(
            session, team_id=team_id, role=role, enabled=enabled
        )
        return AgentListOut(items=[_agent_out(a) for a in agents])


async def list_tools(*, principal: Principal) -> list[ToolOut]:
    """列出当前平台注册的工具（前端用来勾选 Agent 的 tools）。"""
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    return [
        ToolOut(name=spec.name, description=spec.description, parameters=spec.parameters)
        for spec in specs_for(available_tool_names())
    ]


async def get_agent(*, principal: Principal, agent_id: uuid.UUID) -> AgentOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        agent = await agent_repo.get(session, agent_id=agent_id, team_id=team_id)
        if agent is None:
            raise AgentNotFound()
        return _agent_out(agent)


async def create_agent(*, principal: Principal, payload: AgentCreateIn) -> AgentOut:
    team_id = _active_team(principal)
    require_permission(principal, "model:admin", team_id=team_id)

    async with transaction() as session:
        await _assert_provider(session, team_id=team_id, provider_id=payload.provider_id)
        existing = await agent_repo.get_by_name(session, team_id=team_id, name=payload.name.strip())
        if existing is not None:
            raise AgentNameExists(details={"name": payload.name.strip()})

        fields = _version_fields(payload)
        skills = fields["skills"]
        # Day 10：skills 不再是自由文本，必须指向本团队已导入的 Skill
        await skill_service.assert_bindable(session, team_id=team_id, slugs=skills)
        _assert_tools(fields["tools"])

        try:
            agent = await agent_repo.create(
                session,
                team_id=team_id,
                name=payload.name.strip(),
                role=payload.role,
                description=payload.description,
                provider_id=payload.provider_id,
                model=payload.model,
                current_version=1,
                enabled=True,
                created_by=principal.user_id,
            )
        except IntegrityError as exc:  # 并发下同名
            raise AgentNameExists(details={"name": payload.name.strip()}) from exc

        await agent_repo.add_version(
            session,
            agent_id=agent.id,
            version=1,
            system_prompt=payload.system_prompt,
            output_schema=payload.output_schema,
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
            max_steps=payload.max_steps,
            skills=skills,
            tools=fields["tools"],
            created_by=principal.user_id,
        )
        await session.flush()
        await session.refresh(agent)
        return _agent_out(agent)


async def update_agent(
    *, principal: Principal, agent_id: uuid.UUID, payload: AgentPatchIn
) -> AgentOut:
    team_id = _active_team(principal)
    require_permission(principal, "model:admin", team_id=team_id)

    async with transaction() as session:
        agent = await agent_repo.get(session, agent_id=agent_id, team_id=team_id)
        if agent is None:
            raise AgentNotFound()

        if payload.name is not None:
            new_name = payload.name.strip()
            if new_name != agent.name:
                conflict = await agent_repo.get_by_name(session, team_id=team_id, name=new_name)
                if conflict is not None:
                    raise AgentNameExists(details={"name": new_name})
                agent.name = new_name
        if payload.description is not None:
            agent.description = payload.description
        if payload.model is not None:
            agent.model = payload.model
        if payload.provider_id is not None:
            await _assert_provider(session, team_id=team_id, provider_id=payload.provider_id)
            agent.provider_id = payload.provider_id
        if payload.enabled is not None:
            agent.enabled = payload.enabled

        current = _current_version_obj(agent)
        base = {
            "system_prompt": current.system_prompt,
            "output_schema": current.output_schema,
            "temperature": current.temperature,
            "max_tokens": current.max_tokens,
            "max_steps": current.max_steps,
            "skills": list(current.skills),
            "tools": list(current.tools),
        }
        merged = _version_fields(payload, base)
        changed = {key: value for key, value in merged.items() if base.get(key) != value}
        if changed:
            await skill_service.assert_bindable(
                session, team_id=team_id, slugs=merged["skills"]
            )
            _assert_tools(merged["tools"])
            next_version = await agent_repo.max_version(session, agent_id=agent.id) + 1
            await agent_repo.add_version(
                session,
                agent_id=agent.id,
                version=next_version,
                system_prompt=merged["system_prompt"],
                output_schema=merged["output_schema"],
                temperature=merged["temperature"],
                max_tokens=merged["max_tokens"],
                max_steps=merged["max_steps"],
                skills=merged["skills"],
                tools=merged["tools"],
                created_by=principal.user_id,
            )
            agent.current_version = next_version

        await session.flush()
        await session.refresh(agent)
        return _agent_out(agent)


async def delete_agent(*, principal: Principal, agent_id: uuid.UUID) -> None:
    team_id = _active_team(principal)
    require_permission(principal, "model:admin", team_id=team_id)
    async with transaction() as session:
        agent = await agent_repo.get(session, agent_id=agent_id, team_id=team_id)
        if agent is None:
            raise AgentNotFound()
        await session.delete(agent)


async def list_versions(*, principal: Principal, agent_id: uuid.UUID) -> list[AgentVersionOut]:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        agent = await agent_repo.get(session, agent_id=agent_id, team_id=team_id)
        if agent is None:
            raise AgentNotFound()
        items = await agent_repo.list_versions(session, agent_id=agent_id)
        return [_version_out(item) for item in items]


# ------------------------------ 执行 ------------------------------


def _extract_json(content: str) -> Any:
    """模型很爱加 ```json 围栏或前后寒暄，这里做最小必要清理。"""
    text = content.strip()
    text = _JSON_FENCE.sub("", text)
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        text = text[start : end + 1]
    return json.loads(text)


def _messages_for(
    version: AgentVersion, user_input: str, skill_prompt: str = ""
) -> list[dict[str, str]]:
    system = version.system_prompt
    if skill_prompt:
        # Skill 正文放在 system prompt 之后、输出要求之前：规范先于格式，格式最后强调
        system = f"{system}\n\n{skill_prompt}"
    if version.output_schema:
        schema_text = json.dumps(version.output_schema, ensure_ascii=False)
        system = (
            f"{system}\n\n输出要求：只输出一个 JSON 对象，不要 Markdown 代码块、"
            f"不要解释文字。必须符合以下 JSON Schema：\n{schema_text}"
        )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user_input},
    ]


def _run_out(run: AgentRun) -> RunOut:
    output = run.output or {}
    raw_skills = (run.input or {}).get("skills") or []
    skills: list[RunSkillOut] = []
    for item in raw_skills:
        if isinstance(item, dict):
            try:
                skills.append(RunSkillOut(**item))
            except TypeError:  # 旧数据的字段可能不全：宁可少显示，也不要 500
                continue
    tool_calls: list[RunToolOut] = []
    for item in output.get("tool_calls") or []:
        if isinstance(item, dict):
            try:
                tool_calls.append(RunToolOut(**item))
            except TypeError:
                continue
    return RunOut(
        id=run.id,
        agent_id=run.agent_id,
        agent_version=run.agent_version,
        status=run.status,
        text=str(output.get("text", "")),
        data=output.get("data"),
        prompt_tokens=run.prompt_tokens,
        completion_tokens=run.completion_tokens,
        total_tokens=run.total_tokens,
        latency_ms=run.latency_ms,
        error_code=run.error_code,
        error_message=run.error_message,
        created_at=run.created_at,
        skills=skills,
        tool_calls=tool_calls,
    )


async def _record_run(**fields: Any) -> AgentRun:
    async with transaction() as session:
        run = await agent_repo.add_run(session, **fields)
        await session.flush()
        await session.refresh(run)
        return run


def _tool_arguments(raw: str) -> dict[str, Any] | None:
    """模型给的参数串必须能解析成 JSON 对象；解析失败返回 None，绝不抛给调用方。"""
    if not raw or not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


async def execute_agent(
    *,
    team_id: uuid.UUID,
    agent_id: uuid.UUID,
    user_input: str,
    project_id: uuid.UUID | None = None,
) -> RunOut:
    """执行一次 Agent，**不做权限校验**。

    调用方必须先确认「这个团队有权调用这个 Agent」。对外接口走 `run_agent`，
    流水线执行器在创建时已校验过权限，因此可以直接调这里 —— 否则后台任务
    还得伪造一个 Principal 才能跑，等于把 RBAC 变成装饰。
    """
    async with get_session_factory()() as session:
        agent = await agent_repo.get(session, agent_id=agent_id, team_id=team_id)
        if agent is None:
            raise AgentNotFound()
        if not agent.enabled:
            raise AgentDisabled(details={"agent": agent.name})
        if agent.provider_id is None:
            raise AgentProviderMissing(details={"agent": agent.name})
        version = _current_version_obj(agent)
        tool_names = list(version.tools)
        if tool_names and project_id is None:
            # 工具都作用于项目工作区：没有项目就无从下手，先拒绝，避免白花一次模型调用
            raise AgentProjectRequired(details={"tools": tool_names})
        # Day 10：Skill 在执行时解析并锁定版本；缺 Skill 直接失败，不静默跳过
        bindings = await skill_service.resolve_for_run(
            session, team_id=team_id, slugs=list(version.skills)
        )
        skill_prompt = skill_service.render_prompt(bindings.items)
        skill_snapshot = [
            {
                "slug": item.slug,
                "name": item.name,
                "version": item.version,
                "semver": item.semver,
                "enabled": item.enabled,
                "injected": item.enabled,
                "checksum": item.checksum,
            }
            for item in bindings.items
        ]
        # 复制出快照：异步调用期间 ORM 对象可能过期
        snapshot = {
            "id": agent.id,
            "name": agent.name,
            "model": agent.model,
            "provider_id": agent.provider_id,
            "version": version.version,
        }
        messages: list[dict[str, Any]] = _messages_for(version, user_input, skill_prompt)
        temperature = version.temperature
        max_tokens = version.max_tokens
        max_steps = version.max_steps
        output_schema = version.output_schema

    base_fields = {
        "team_id": team_id,
        "agent_id": snapshot["id"],
        "agent_version": snapshot["version"],
        "project_id": project_id,
        "input": {"text": user_input, "skills": skill_snapshot, "tools": tool_names},
    }

    tool_defs = [spec.schema() for spec in specs_for(tool_names)] if tool_names else []
    tool_events: list[dict[str, Any]] = []
    prompt_tokens = completion_tokens = total_tokens = 0
    started = time.perf_counter()
    rounds = 0
    final_text = ""
    completion = None
    try:
        while True:
            completion = await provider_service.complete(
                team_id=team_id,
                provider_id=snapshot["provider_id"],
                model=snapshot["model"],
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                project_id=project_id,
                agent_id=snapshot["id"],
                agent_name=snapshot["name"],
                tools=tool_defs or None,
            )
            prompt_tokens += completion.prompt_tokens
            completion_tokens += completion.completion_tokens
            total_tokens += completion.total_tokens

            if not completion.tool_calls:
                final_text = completion.content
                break

            rounds += 1
            if rounds > max_steps:
                raise AgentStepsExceeded(
                    details={
                        "max_steps": max_steps,
                        "tool_calls": len(tool_events),
                        "hint": "调大该 Agent 的 max_steps，或把复杂任务拆成多个 Agent",
                    }
                )
            messages.append(
                {
                    "role": "assistant",
                    "content": completion.content or None,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {"name": call.name, "arguments": call.arguments},
                        }
                        for call in completion.tool_calls
                    ],
                }
            )
            for call in completion.tool_calls:
                arguments = _tool_arguments(call.arguments)
                if arguments is None:
                    # 参数不是 JSON 对象：不执行工具，把错误回给模型让它重试
                    arguments = {}
                    outcome = ToolOutcome(
                        ok=False,
                        content="工具参数不是合法的 JSON 对象，请重新调用并给出 JSON object。",
                        error_code="TOOL_ARGUMENTS_INVALID",
                    )
                else:
                    outcome = await execute_tool(
                        call.name,
                        ToolContext(team_id=team_id, project_id=project_id),
                        arguments,
                    )
                step = len(tool_events) + 1
                tool_events.append(
                    {
                        "step": step,
                        "tool": call.name,
                        "arguments": arguments,
                        "status": "ok" if outcome.ok else "error",
                        "exit_code": outcome.exit_code,
                        "duration_ms": outcome.duration_ms,
                        "output_preview": (outcome.content or "")[:2000],
                        "error_code": outcome.error_code,
                    }
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": outcome.content
                        or ("" if outcome.ok else (outcome.error_code or "工具执行失败")),
                    }
                )
    except ModelProviderError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        await _record_run(
            **base_fields,
            status="error",
            output={"tool_calls": tool_events},
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            error_code=exc.code,
            error_message=str(exc.message)[:512],
        )
        raise
    except AgentStepsExceeded:
        latency_ms = int((time.perf_counter() - started) * 1000)
        await _record_run(
            **base_fields,
            status="error",
            output={
                "text": completion.content if completion is not None else "",
                "tool_calls": tool_events,
            },
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=latency_ms,
            error_code="AGENT_STEPS_EXCEEDED",
            error_message=f"工具调用步数超过上限 {max_steps}",
        )
        raise

    latency_ms = int((time.perf_counter() - started) * 1000)
    parsed: Any | None = None
    if output_schema:
        if completion is not None and completion.finish_reason == "length":
            # 截断是最常见也最容易被误判成「模型不会输出 JSON」的原因，单独给出提示
            await _record_run(
                **base_fields,
                status="error",
                output={"text": final_text, "tool_calls": tool_events},
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                latency_ms=latency_ms,
                error_code="AGENT_OUTPUT_INVALID",
                error_message="output truncated by max_tokens",
            )
            raise AgentOutputInvalid(
                details={
                    "hint": "模型输出被 max_tokens 截断：调大该 Agent 的 max_tokens，或缩小 output_schema",
                    "max_tokens": max_tokens,
                    "finish_reason": completion.finish_reason,
                }
            )
        try:
            parsed = _extract_json(final_text)
        except (ValueError, json.JSONDecodeError) as exc:
            await _record_run(
                **base_fields,
                status="error",
                output={"text": final_text, "tool_calls": tool_events},
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
                latency_ms=latency_ms,
                error_code="AGENT_OUTPUT_INVALID",
                error_message=str(exc)[:512],
            )
            raise AgentOutputInvalid(
                details={
                    "preview": final_text[:500],
                    "hint": "模型没有按 JSON Schema 输出；可降低 temperature 或放宽 schema",
                }
            ) from exc

    run = await _record_run(
        **base_fields,
        status="ok",
        output={"text": final_text, "data": parsed, "tool_calls": tool_events},
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        latency_ms=latency_ms,
        error_code=None,
        error_message=None,
    )
    if tool_events:
        # 审计行独立事务：即使这里失败也不该把已经成功的运行判成失败
        async with transaction() as session:
            for event in tool_events:
                await agent_repo.add_tool_call(
                    session,
                    run_id=run.id,
                    team_id=team_id,
                    step=event["step"],
                    tool=event["tool"],
                    arguments=event["arguments"],
                    status=event["status"],
                    exit_code=event["exit_code"],
                    duration_ms=event["duration_ms"],
                    output_preview=event["output_preview"],
                    error_code=event["error_code"],
                )
    return _run_out(run)


async def run_agent(*, principal: Principal, agent_id: uuid.UUID, payload: RunIn) -> RunOut:
    team_id = _active_team(principal)
    # 执行 Agent 会花团队的钱，按「开发动作」要求 member 及以上，与调用模型一致。
    require_permission(principal, "project:write", team_id=team_id)
    return await execute_agent(
        team_id=team_id,
        agent_id=agent_id,
        user_input=payload.input,
        project_id=payload.project_id,
    )


async def list_runs(
    *, principal: Principal, agent_id: uuid.UUID, limit: int = 20
) -> RunListOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        agent = await agent_repo.get(session, agent_id=agent_id, team_id=team_id)
        if agent is None:
            raise AgentNotFound()
        runs = await agent_repo.list_runs(
            session, agent_id=agent_id, team_id=team_id, limit=limit
        )
        return RunListOut(items=[_run_out(item) for item in runs])
