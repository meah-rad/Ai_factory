"""认证服务：注册、登录、刷新、登出（ADR-017）。

事务边界：本层用 `transaction()` 包住「校验 + 写库 + 签发 token」，
保证不会出现「token 发出去了但用户没落库」这种半成品状态。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import throttle
from app.core.config import get_settings
from app.core.db import transaction
from app.core.errors import (
    AuthEmailTaken,
    AuthInvalidCredentials,
    AuthRateLimited,
    AuthRefreshRevoked,
    Forbidden,
    Unauthenticated,
    ValidationFailed,
)
from app.core.logging import get_logger
from app.core.rbac import Role
from app.core.security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    mask_email,
    new_family_id,
    new_refresh_token,
    password_needs_rehash,
    verify_password,
)
from app.modules.m01_users.models.token import RefreshToken
from app.modules.m01_users.models.team import Team
from app.modules.m01_users.models.user import User
from app.modules.m01_users.repo import team_repo, token_repo, user_repo
from app.modules.m01_users.service import locale_service

logger = get_logger(__name__)

# 用户不存在时也要跑一次等价的哈希校验，避免用响应时间区分「邮箱存在」与否
_DUMMY_HASH = hash_password("dummy-password-for-timing")


@dataclass(frozen=True, slots=True)
class AuthTokens:
    access_token: str
    access_expires_in: int
    refresh_token: str
    refresh_expires_in: int
    token_type: str = "bearer"


@dataclass(frozen=True, slots=True)
class AuthResult:
    user: User
    tokens: AuthTokens


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def register_user(
    *,
    email: str,
    password: str,
    display_name: str,
    locale: str | None,
    user_agent: str | None,
) -> AuthResult:
    settings = get_settings()
    normalized = normalize_email(email)
    _assert_password_policy(password, settings.password_min_length)
    locale_code = await locale_service.assert_locale(
        locale or await locale_service.default_locale()
    )

    try:
        async with transaction() as session:
            if await user_repo.get_by_email(session, normalized) is not None:
                raise AuthEmailTaken()
            user = await user_repo.create(
                session,
                email=normalized,
                password_hash=hash_password(password),
                display_name=display_name.strip(),
                locale=locale_code,
            )
            tokens = await _issue_tokens(session, user, user_agent=user_agent)
    except IntegrityError as exc:  # 并发注册同一邮箱时唯一约束兜底
        raise AuthEmailTaken() from exc

    logger.info("user_registered", extra={"user_id": str(user.id), "email": mask_email(normalized)})
    return AuthResult(user=user, tokens=tokens)


async def login_user(
    *,
    email: str,
    password: str,
    client_ip: str,
    user_agent: str | None,
) -> AuthResult:
    settings = get_settings()
    normalized = normalize_email(email)

    failures, retry_after = await throttle.failure_state(email=normalized, ip=client_ip)
    if failures >= settings.login_max_failures and retry_after > 0:
        raise AuthRateLimited(
            details={"retry_after_seconds": retry_after, "failures": failures}
        )

    async with transaction() as session:
        user = await user_repo.get_by_email(session, normalized)
        if user is None:
            verify_password(password, _DUMMY_HASH)
            await _fail(email=normalized, ip=client_ip)
            raise AuthInvalidCredentials()
        if not verify_password(password, user.password_hash):
            await _fail(email=normalized, ip=client_ip)
            raise AuthInvalidCredentials()
        if not user.is_active:
            raise Forbidden("账号已被停用")

        await throttle.clear(email=normalized, ip=client_ip)
        now = datetime.now(UTC)
        await user_repo.touch_last_login(session, user.id, now)
        if password_needs_rehash(user.password_hash):
            await user_repo.set_password_hash(session, user.id, hash_password(password))
        tokens = await _issue_tokens(session, user, user_agent=user_agent)

    logger.info("user_login", extra={"user_id": str(user.id), "email": mask_email(normalized)})
    return AuthResult(user=user, tokens=tokens)


async def refresh_tokens(
    *, refresh_token: str, user_agent: str | None
) -> AuthTokens:
    settings = get_settings()
    token_hash = hash_refresh_token(refresh_token)
    now = datetime.now(UTC)
    reused = False
    access_token = ""
    expires_in = 0
    new_token = ""

    # 注意：撤销必须**先提交**再抛错。在 `transaction()` 里直接 raise 会回滚掉撤销动作，
    # 复用检测就形同虚设（Day 3 实测踩到：family 里的 token 仍然可用）。
    async with transaction() as session:
        row = await token_repo.get_by_hash(session, token_hash)
        if row is None:
            raise AuthRefreshRevoked()

        if row.revoked_at is not None:
            # 已撤销的 token 再次出现 = 泄露信号：连带撤销整条 family
            revoked = await token_repo.revoke_family(
                session, family_id=row.family_id, when=now
            )
            logger.warning(
                "refresh_token_reuse",
                extra={
                    "user_id": str(row.user_id),
                    "family_id": str(row.family_id),
                    "revoked_in_family": revoked,
                },
            )
            reused = True
        elif row.expires_at <= now:
            await token_repo.revoke(session, token_id=row.id, when=now)
            reused = True
        else:
            user = await user_repo.get_by_id(session, row.user_id)
            if user is None or not user.is_active:
                raise AuthRefreshRevoked()

            new_token = new_refresh_token()
            replacement = await token_repo.create(
                session,
                user_id=user.id,
                family_id=row.family_id,  # 同一条会话链
                token_hash=hash_refresh_token(new_token),
                expires_at=now + timedelta(days=settings.refresh_token_ttl_days),
                user_agent=user_agent,
            )
            await token_repo.revoke(
                session, token_id=row.id, when=now, replaced_by=replacement.id
            )
            access_token, expires_in = create_access_token(user.id)

    if reused:
        raise AuthRefreshRevoked()

    return AuthTokens(
        access_token=access_token,
        access_expires_in=expires_in,
        refresh_token=new_token,
        refresh_expires_in=settings.refresh_token_ttl_days * 86_400,
    )


async def logout(*, refresh_token: str) -> None:
    """幂等：token 不存在也返回成功，避免泄漏「这个 token 是否有效」。"""
    token_hash = hash_refresh_token(refresh_token)
    now = datetime.now(UTC)
    async with transaction() as session:
        row = await token_repo.get_by_hash(session, token_hash)
        if row is not None:
            await token_repo.revoke_family(session, family_id=row.family_id, when=now)


async def load_user_for_token(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await user_repo.get_by_id(session, user_id)
    if user is None or not user.is_active:
        raise Unauthenticated()
    return user


async def load_me(
    *, session: AsyncSession, user_id: uuid.UUID
) -> tuple[User, list[tuple[Team, Role]]]:
    """/auth/me 的数据装配。

    放在 service 而不是路由里，是为了让 HTTP 层保持「只做协议转换」——
    backend/.importlinter 会拦住 api 直接 import repo。
    """
    user = await load_user_for_token(session, user_id)
    rows = await team_repo.list_for_user(session, user.id)
    return user, rows


# ------------------------------ 内部 ------------------------------


async def _issue_tokens(
    session: AsyncSession, user: User, *, user_agent: str | None
) -> AuthTokens:
    settings = get_settings()
    now = datetime.now(UTC)
    plain = new_refresh_token()
    await token_repo.create(
        session,
        user_id=user.id,
        family_id=new_family_id(),
        token_hash=hash_refresh_token(plain),
        expires_at=now + timedelta(days=settings.refresh_token_ttl_days),
        user_agent=user_agent,
    )
    access_token, expires_in = create_access_token(user.id)
    return AuthTokens(
        access_token=access_token,
        access_expires_in=expires_in,
        refresh_token=plain,
        refresh_expires_in=settings.refresh_token_ttl_days * 86_400,
    )


async def _fail(*, email: str, ip: str) -> None:
    settings = get_settings()
    count = await throttle.register_failure(
        email=email, ip=ip, window_seconds=settings.login_lock_minutes * 60
    )
    logger.warning(
        "login_failed",
        extra={"email": mask_email(email), "failures": count},
    )


def _assert_password_policy(password: str, min_length: int) -> None:
    if len(password) < min_length:
        raise ValidationFailed(
            f"密码至少 {min_length} 位",
            details={"field": "password", "min_length": min_length},
        )
    if len(password) > 128:
        raise ValidationFailed("密码不能超过 128 位", details={"field": "password"})


# 供 api 层复用的令牌行类型（避免 api 直接 import models）
RefreshTokenRow = RefreshToken
