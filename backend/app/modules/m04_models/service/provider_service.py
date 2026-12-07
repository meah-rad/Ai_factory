"""M04 服务层：供应商 CRUD、连接测试、对话调用与用量计量。

三条不变量
----------
1. **明文 API Key 不落库、不回传**：入库前 `encrypt_secret`，出参只有 `api_key_last4`。
2. **供应商是团队资源**：所有入口先 `principal.active_team_id` + `require_permission`。
3. **每次上游调用都留一行计量**（成功与失败都留）：否则 Day 21 的成本统计会漏掉
   那些「花了 token 但报错」的调用。
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.core.crypto import SecretDecryptionError, decrypt_secret, encrypt_secret, mask_secret
from app.core.db import get_session_factory, transaction
from app.core.errors import (
    ModelProviderDisabled,
    ModelProviderError,
    ModelProviderNameExists,
    ModelProviderNotFound,
    TeamRequired,
    ValidationFailed,
)
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m04_models.models.provider import Provider
from app.modules.m04_models.repo import provider_repo
from app.modules.m04_models.schemas.provider import (
    ChatIn,
    ModelSpec,
    ProviderCreateIn,
    ProviderOut,
    ProviderPatchIn,
    TokenUsage,
    UsageEventListOut,
    UsageEventOut,
)
from app.modules.m04_models.service.adapter import (
    OpenAICompatibleClient,
    ProviderRequestError,
    ToolCall,
)

# 推理模型预算升级的上限：再高就会让单次调用变得又慢又贵，且超出多数网关的
# max_tokens 限制。一次升级拿不到正文，就应当让调用方缩小输出结构，而不是继续翻倍。
_ESCALATION_CAP_TOKENS = 8192


def model_pricing(provider: Provider, model: str) -> tuple[float, float]:
    """返回 `(输入单价, 输出单价)`，单位：美元 / 100 万 token。

    价格随 `Provider.models` 保存。未配置或模型不在清单里一律按 0 计，
    宁可在界面上显示“未配置价格”，也不替用户猜一个数字。
    """
    for item in provider.models:
        if item.get("id") == model:
            return (
                float(item.get("input_usd_per_1m") or 0),
                float(item.get("output_usd_per_1m") or 0),
            )
    return 0.0, 0.0


def estimate_cost_usd(
    *, prompt_tokens: int, completion_tokens: int, input_usd_per_1m: float, output_usd_per_1m: float
) -> float:
    """按 token 数折算美元，保留 6 位小数（与 NUMERIC(14,6) 对齐）。"""
    cost = (
        prompt_tokens * input_usd_per_1m
        + completion_tokens * output_usd_per_1m
    ) / 1_000_000
    return round(cost, 6)


def _active_team(principal: Principal) -> uuid.UUID:
    """与 M02 的 `active_team` 同义；M04 不依赖 M02，故本地保留一份。"""
    team_id = principal.active_team_id
    if team_id is None:
        raise TeamRequired()
    return team_id


def _to_out(provider: Provider) -> ProviderOut:
    return ProviderOut(
        id=provider.id,
        team_id=provider.team_id,
        name=provider.name,
        kind=provider.kind,
        base_url=provider.base_url,
        resolve_ips=provider.resolve_ips,
        models=[ModelSpec.model_validate(item) for item in provider.models],
        enabled=provider.enabled,
        api_key_last4=provider.api_key_last4,
        has_key=bool(provider.api_key_cipher),
        created_at=provider.created_at,
        updated_at=provider.updated_at,
    )


def _client(provider: Provider) -> OpenAICompatibleClient:
    try:
        api_key = decrypt_secret(provider.api_key_cipher)
    except SecretDecryptionError as exc:
        raise ModelProviderError(
            "API Key 无法解密（SECRET_KEY 可能已更换），请在供应商设置里重新填写",
            details={"reason": "secret_unreadable"},
        ) from exc
    return OpenAICompatibleClient(
        base_url=provider.base_url,
        api_key=api_key,
        resolve_ips=provider.resolve_ips,
    )


def _models_payload(models: list[ModelSpec]) -> list[dict[str, Any]]:
    return [
        {
            "id": item.id,
            "display_name": item.display_name or item.id,
            "context_window": item.context_window,
            "input_usd_per_1m": item.input_usd_per_1m,
            "output_usd_per_1m": item.output_usd_per_1m,
        }
        for item in models
    ]


# ------------------------------ 查询 ------------------------------


async def list_providers(*, principal: Principal) -> list[ProviderOut]:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        providers = await provider_repo.list_for_team(session, team_id=team_id)
    return [_to_out(provider) for provider in providers]


async def get_provider(*, principal: Principal, provider_id: uuid.UUID) -> ProviderOut:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    async with get_session_factory()() as session:
        provider = await provider_repo.get(
            session, provider_id=provider_id, team_id=team_id
        )
    if provider is None:
        raise ModelProviderNotFound()
    return _to_out(provider)


# ------------------------------ 写入 ------------------------------


async def create_provider(
    *, principal: Principal, payload: ProviderCreateIn
) -> ProviderOut:
    team_id = _active_team(principal)
    require_permission(principal, "model:admin", team_id=team_id)

    name = payload.name.strip()
    if not name:
        raise ValidationFailed("供应商名称不能为空", details={"field": "name"})

    async with transaction() as session:
        existing = await provider_repo.get_by_name(
            session, team_id=team_id, name=name
        )
        if existing is not None:
            raise ModelProviderNameExists(details={"name": name})
        try:
            provider = await provider_repo.create(
                session,
                team_id=team_id,
                name=name,
                kind=payload.kind,
                base_url=payload.base_url,
                resolve_ips=payload.resolve_ips,
                api_key_cipher=encrypt_secret(payload.api_key.strip()),
                api_key_last4=mask_secret(payload.api_key.strip()),
                models=_models_payload(payload.models),
                enabled=payload.enabled,
                created_by=principal.user_id,
            )
        except IntegrityError as exc:  # 并发同名
            raise ModelProviderNameExists(details={"name": name}) from exc
        await session.flush()
        await session.refresh(provider)
        return _to_out(provider)


async def update_provider(
    *, principal: Principal, provider_id: uuid.UUID, payload: ProviderPatchIn
) -> ProviderOut:
    team_id = _active_team(principal)
    require_permission(principal, "model:admin", team_id=team_id)

    async with transaction() as session:
        provider = await provider_repo.get(
            session, provider_id=provider_id, team_id=team_id
        )
        if provider is None:
            raise ModelProviderNotFound()

        if payload.name is not None:
            new_name = payload.name.strip()
            if not new_name:
                raise ValidationFailed("供应商名称不能为空", details={"field": "name"})
            if new_name != provider.name:
                conflict = await provider_repo.get_by_name(
                    session, team_id=team_id, name=new_name
                )
                if conflict is not None:
                    raise ModelProviderNameExists(details={"name": new_name})
                provider.name = new_name
        if payload.base_url is not None:
            provider.base_url = payload.base_url
        if payload.resolve_ips is not None:
            # 空串 = 清除固定地址，回到系统 DNS
            provider.resolve_ips = payload.resolve_ips or None
        if payload.api_key is not None:
            api_key = payload.api_key.strip()
            provider.api_key_cipher = encrypt_secret(api_key)
            provider.api_key_last4 = mask_secret(api_key)
        if payload.models is not None:
            provider.models = _models_payload(payload.models)
        if payload.enabled is not None:
            provider.enabled = payload.enabled

        await session.flush()
        await session.refresh(provider)
        return _to_out(provider)


async def delete_provider(*, principal: Principal, provider_id: uuid.UUID) -> None:
    team_id = _active_team(principal)
    require_permission(principal, "model:admin", team_id=team_id)
    async with transaction() as session:
        provider = await provider_repo.get(
            session, provider_id=provider_id, team_id=team_id
        )
        if provider is None:
            raise ModelProviderNotFound()
        await session.delete(provider)


# ------------------------------ 连接测试 ------------------------------


async def test_provider(
    *,
    principal: Principal,
    provider_id: uuid.UUID,
    model: str | None = None,
    prompt: str = "Reply with the single word: pong",
) -> dict[str, Any]:
    """测试**不抛 502**：连接失败本身就是要返回的结果，而不是服务器错误。"""
    team_id = _active_team(principal)
    require_permission(principal, "model:admin", team_id=team_id)

    async with get_session_factory()() as session:
        provider = await provider_repo.get(
            session, provider_id=provider_id, team_id=team_id
        )
    if provider is None:
        raise ModelProviderNotFound()

    client = _client(provider)
    started = time.perf_counter()
    models: list[str] = []
    upstream_status: int | None = None
    message = ""
    reply: str | None = None
    ok = True

    try:
        models = await client.list_models()
    except ProviderRequestError as exc:
        upstream_status = exc.upstream_status
        message = exc.message
        # `/models` 可能没实现（不少中转站），只有 401/403 才算真失败
        ok = exc.upstream_status not in (401, 403)

    if model:
        try:
            result = await client.chat(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                # 推理模型会把预算先花在思考上，给足 512 才算「测通」
                max_tokens=512,
            )
            reply = result.content
            ok = True
        except ProviderRequestError as exc:
            ok = False
            upstream_status = exc.upstream_status or upstream_status
            message = exc.message

    latency_ms = int((time.perf_counter() - started) * 1000)
    if not message:
        message = "连接正常" if ok else "连接失败"
    return {
        "ok": ok,
        "latency_ms": latency_ms,
        "upstream_status": upstream_status,
        "models": models,
        "reply": reply,
        "message": message,
    }


# ------------------------------ 对话 ------------------------------


@dataclass(frozen=True, slots=True)
class Completion:
    """一次模型调用的结果（含计量信息），供 M03 Agent 等内部模块复用。"""

    provider_name: str
    model: str
    content: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    latency_ms: int
    usage_event_id: int
    usage_estimated: bool
    finish_reason: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()


async def complete(
    *,
    team_id: uuid.UUID,
    provider_id: uuid.UUID,
    model: str,
    messages: list[dict[str, Any]],
    temperature: float = 0.2,
    max_tokens: int = 1024,
    project_id: uuid.UUID | None = None,
    agent_id: uuid.UUID | None = None,
    agent_name: str | None = None,
    tools: list[dict[str, Any]] | None = None,
) -> Completion:
    """供应商无关的一次补全。

    **不做权限校验**（调用方负责）：M03 的 Agent 执行器已经校验过团队与权限，
    再校验一次只会让「谁有权执行 Agent」这件事出现两个真相。
    """
    async with get_session_factory()() as session:
        provider = await provider_repo.get(
            session, provider_id=provider_id, team_id=team_id
        )
    if provider is None:
        raise ModelProviderNotFound()
    if not provider.enabled:
        raise ModelProviderDisabled(details={"provider": provider.name})

    allowed = [item["id"] for item in provider.models]
    if allowed and model not in allowed:
        raise ValidationFailed(
            "该供应商未配置此模型",
            details={"field": "model", "allowed": allowed},
        )

    input_price, output_price = model_pricing(provider, model)
    client = _client(provider)
    # 推理模型把预算花光只会留下 reasoning_content，表现为「上游没吐正文」。
    # 这不是供应商故障，放大一档预算就能拿到正文，因此在这里做**一次**有限的升级重试，
    # 而不是把「调大 max_tokens」变成每个调用方的责任（Agent、流水线、以后的任务编排都会踩）。
    budget = max_tokens
    escalated = False
    while True:
        started = time.perf_counter()
        try:
            result = await client.chat(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=budget,
                tools=tools,
            )
            break
        except ProviderRequestError as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            await _record_usage(
                team_id=team_id,
                provider_id=provider.id,
                project_id=project_id,
                model=model,
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
                latency_ms=latency_ms,
                cost_usd=0.0,
                status="error",
                error_code=exc.upstream_code or "MODEL_PROVIDER_ERROR",
                agent_id=agent_id,
                agent_name=agent_name,
            )
            if exc.reasoning_only and not escalated and budget < _ESCALATION_CAP_TOKENS:
                escalated = True
                budget = min(budget * 2, _ESCALATION_CAP_TOKENS)
                continue
            raise ModelProviderError(
                exc.message,
                details={
                    "upstream_status": exc.upstream_status,
                    "upstream_code": exc.upstream_code,
                    "provider": provider.name,
                },
            ) from exc

    event = await _record_usage(
        team_id=team_id,
        provider_id=provider.id,
        project_id=project_id,
        model=model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        total_tokens=result.total_tokens,
        latency_ms=result.latency_ms,
        cost_usd=estimate_cost_usd(
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            input_usd_per_1m=input_price,
            output_usd_per_1m=output_price,
        ),
        status="ok",
        error_code=None,
        agent_id=agent_id,
        agent_name=agent_name,
    )
    return Completion(
        provider_name=provider.name,
        model=model,
        content=result.content,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        total_tokens=result.total_tokens,
        latency_ms=result.latency_ms,
        usage_event_id=event.id,
        usage_estimated=result.usage_estimated,
        finish_reason=result.finish_reason,
        tool_calls=result.tool_calls,
    )


async def chat(
    *,
    principal: Principal,
    provider_id: uuid.UUID,
    payload: ChatIn,
) -> dict[str, Any]:
    team_id = _active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)

    completion = await complete(
        team_id=team_id,
        provider_id=provider_id,
        model=payload.model,
        messages=[{"role": m.role, "content": m.content} for m in payload.messages],
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
        project_id=payload.project_id,
    )
    return {
        "provider": completion.provider_name,
        "model": completion.model,
        "content": completion.content,
        "usage": TokenUsage(
            prompt_tokens=completion.prompt_tokens,
            completion_tokens=completion.completion_tokens,
            total_tokens=completion.total_tokens,
        ),
        "latency_ms": completion.latency_ms,
        "usage_event_id": completion.usage_event_id,
    }


async def _record_usage(**kwargs: Any) -> Any:
    async with transaction() as session:
        event = await provider_repo.add_usage(session, **kwargs)
        await session.flush()
        return event


# ------------------------------ 用量 ------------------------------


async def usage_summary(
    *,
    principal: Principal,
    provider_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    since_hours: int = 24,
) -> dict[str, Any]:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    since = datetime.now(timezone.utc) - timedelta(hours=since_hours)
    async with get_session_factory()() as session:
        return await provider_repo.usage_summary(
            session,
            team_id=team_id,
            provider_id=provider_id,
            project_id=project_id,
            since=since,
        )


async def list_events(
    *,
    principal: Principal,
    provider_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    model: str | None = None,
    status: str | None = None,
    since_hours: int = 24,
    limit: int = 50,
    offset: int = 0,
) -> UsageEventListOut:
    """失败调用也在这里：只统计成功会让“花了钱但报错”从账单上消失。"""
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    since = datetime.now(timezone.utc) - timedelta(hours=since_hours)
    async with get_session_factory()() as session:
        items, total = await provider_repo.list_events(
            session,
            team_id=team_id,
            provider_id=provider_id,
            project_id=project_id,
            model=model,
            status=status,
            since=since,
            limit=limit,
            offset=offset,
        )
    return UsageEventListOut(
        items=[UsageEventOut(**item) for item in items],
        total=total,
        has_more=offset + len(items) < total,
    )


async def project_cost(
    *, team_id: uuid.UUID, project_id: uuid.UUID, since_hours: int = 24 * 7
) -> dict[str, Any]:
    """内部接口：M11 交叉视图用。**不做权限校验**，调用方必须先校验项目权限。"""
    since = datetime.now(timezone.utc) - timedelta(hours=since_hours)
    async with get_session_factory()() as session:
        return await provider_repo.project_cost(
            session, team_id=team_id, project_id=project_id, since=since
        )


async def team_cost_by_project(
    *, team_id: uuid.UUID, since_hours: int = 24 * 7
) -> dict[uuid.UUID, dict[str, Any]]:
    """内部接口：M11 团队看板用，一次返回全团队项目成本。"""
    since = datetime.now(timezone.utc) - timedelta(hours=since_hours)
    async with get_session_factory()() as session:
        return await provider_repo.team_cost_by_project(
            session, team_id=team_id, since=since
        )


async def metrics_by_model(hours: int = 24) -> list[dict[str, Any]]:
    """Prometheus 抓取用：全平台模型消耗，不含任何团队/项目标识。"""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    async with get_session_factory()() as session:
        return await provider_repo.metrics_by_model(session, since=since)
