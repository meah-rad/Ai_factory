"""认证接口（/api/v1/auth）。

路径前缀固定 `/api/v1`（router.py 统一加），这里只写 `/auth/...`。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import client_ip, get_principal
from app.core.config import get_settings
from app.core.db import get_session, get_session_factory
from app.core.principal import Principal
from app.modules.m01_users.service import audit_service, auth_service, team_service
from app.modules.m01_users.schemas.auth import (
    AuthOut,
    LoginIn,
    LogoutIn,
    MeOut,
    RefreshIn,
    RegisterIn,
    TeamBrief,
    TokenOut,
    UserOut,
)
from app.modules.m01_users.service import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _token_out(tokens: auth_service.AuthTokens) -> TokenOut:
    """显式逐字段转换：AuthTokens 是 slots dataclass，没有 __dict__。"""
    return TokenOut(
        access_token=tokens.access_token,
        token_type=tokens.token_type,
        access_expires_in=tokens.access_expires_in,
        refresh_token=tokens.refresh_token,
        refresh_expires_in=tokens.refresh_expires_in,
    )


@router.post("/register", response_model=AuthOut, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterIn, request: Request) -> AuthOut:
    """注册并直接登录（返回一对令牌）。"""
    result = await auth_service.register_user(
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        locale=payload.locale,
        user_agent=request.headers.get("user-agent"),
    )
    return AuthOut(
        user=UserOut.model_validate(result.user),
        tokens=_token_out(result.tokens),
    )


@router.post("/login", response_model=AuthOut)
async def login(payload: LoginIn, request: Request) -> AuthOut:
    email = payload.email
    ip = client_ip(request)
    try:
        result = await auth_service.login_user(
            email=payload.email,
            password=payload.password,
            client_ip=ip,
            user_agent=request.headers.get("user-agent"),
        )
    except Exception:
        # Day 26：登录失败（含限流/停用）也留痕，审计写失败不掩盖原错误。
        try:
            async with get_session_factory()() as session:
                await audit_service.record_login(session, email=email, ip=ip, success=False)
        except Exception:
            pass
        raise
    try:
        async with get_session_factory()() as session:
            first_team = await team_service.first_team_id(session, result.user.id)
            await audit_service.record_login(
                session,
                email=email,
                ip=ip,
                success=True,
                team_id=first_team,
            )
    except Exception:
        pass
    return AuthOut(
        user=UserOut.model_validate(result.user),
        tokens=_token_out(result.tokens),
    )


@router.post("/refresh", response_model=TokenOut)
async def refresh(payload: RefreshIn, request: Request) -> TokenOut:
    """轮换 refresh token；旧 token 立即失效，重放会撤销整条会话链。"""
    tokens = await auth_service.refresh_tokens(
        refresh_token=payload.refresh_token,
        user_agent=request.headers.get("user-agent"),
    )
    return _token_out(tokens)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(payload: LogoutIn) -> Response:
    await auth_service.logout(refresh_token=payload.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=MeOut)
async def me(
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> MeOut:
    """当前用户 + 我加入的团队（前端据此渲染团队切换器）。"""
    user, rows = await auth_service.load_me(
        session=session, user_id=principal.user_id
    )
    teams = [
        TeamBrief(
            id=team.id,
            name=team.name,
            slug=team.slug,
            role=role,
            default_locale=team.default_locale,
        )
        for team, role in rows
    ]
    return MeOut(
        timezone=get_settings().app_timezone,
        is_superadmin=principal.is_superadmin,
        user=UserOut.model_validate(user),
        teams=teams,
        current_team_id=principal.active_team_id,
    )
