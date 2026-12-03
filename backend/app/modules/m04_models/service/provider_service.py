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
)
from app.modules.m04_models.service.adapter import (
    OpenAICompatibleClient,
    ProviderRequestError,
)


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
    return OpenAICompatibleClient(base_url=provider.base_url, api_key=api_key)


def _models_payload(models: list[ModelSpec]) -> list[dict[str, Any]]:
    return [
        {
            "id": item.id,
            "display_name": item.display_name or item.id,
            "context_window": item.context_window,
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


async def chat(
    *,
    principal: Principal,
    provider_id: uuid.UUID,
    payload: ChatIn,
) -> dict[str, Any]:
    team_id = _active_team(principal)
    require_permission(principal, "project:write", team_id=team_id)

    async with get_session_factory()() as session:
        provider = await provider_repo.get(
            session, provider_id=provider_id, team_id=team_id
        )
    if provider is None:
        raise ModelProviderNotFound()
    if not provider.enabled:
        raise ModelProviderDisabled(details={"provider": provider.name})

    allowed = [item["id"] for item in provider.models]
    if allowed and payload.model not in allowed:
        raise ValidationFailed(
            "该供应商未配置此模型",
            details={"field": "model", "allowed": allowed},
        )

    client = _client(provider)
    started = time.perf_counter()
    try:
        result = await client.chat(
            model=payload.model,
            messages=[{"role": m.role, "content": m.content} for m in payload.messages],
            temperature=payload.temperature,
            max_tokens=payload.max_tokens,
        )
    except ProviderRequestError as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        await _record_usage(
            team_id=team_id,
            provider_id=provider.id,
            project_id=payload.project_id,
            model=payload.model,
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            latency_ms=latency_ms,
            status="error",
            error_code=exc.upstream_code or "MODEL_PROVIDER_ERROR",
        )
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
        project_id=payload.project_id,
        model=payload.model,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        total_tokens=result.total_tokens,
        latency_ms=result.latency_ms,
        status="ok",
        error_code=None,
    )
    return {
        "provider": provider.name,
        "model": payload.model,
        "content": result.content,
        "usage": TokenUsage(
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            total_tokens=result.total_tokens,
        ),
        "latency_ms": result.latency_ms,
        "usage_event_id": event.id,
    }


async def _record_usage(**kwargs: Any) -> Any:
    async with transaction() as session:
        event = await provider_repo.add_usage(session, **kwargs)
        await session.flush()
        return event


# ------------------------------ 用量 ------------------------------


async def usage_summary(
    *, principal: Principal, provider_id: uuid.UUID | None = None, since_hours: int = 24
) -> dict[str, Any]:
    team_id = _active_team(principal)
    require_permission(principal, "project:read", team_id=team_id)
    since = datetime.now(timezone.utc) - timedelta(hours=since_hours)
    async with get_session_factory()() as session:
        return await provider_repo.usage_summary(
            session, team_id=team_id, provider_id=provider_id, since=since
        )
