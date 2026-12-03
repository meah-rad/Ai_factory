"""密码哈希与会话令牌（M01，ADR-017）。

三个独立职责，刻意放在 core 而不是某个模块：
- **密码哈希**：PBKDF2-HMAC-SHA256 + 每用户随机盐，600k 轮（OWASP 对 pbkdf2-sha256 的建议量级）。
  用标准库实现是为了不给镜像引入 C 扩展依赖（argon2-cffi 需要编译）；格式里带轮数，
  将来调参可以按 `password_needs_rehash()` 在用户登录时静默升级。
- **access token**：JWT(HS256)，15 分钟，无状态、不可撤销 —— 因此只携带 `sub`，不放角色，
  角色每次请求从库里读（成员变更立即生效，不用等 token 过期）。
- **refresh token**：48 字节随机串，库里只存 SHA-256 摘要；轮换 + 复用检测见 `models/token.py`。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt

from app.core.config import get_settings
from app.core.errors import AuthTokenExpired, Unauthenticated

_ALGORITHM = "HS256"
_PBKDF2_PREFIX = "pbkdf2_sha256"
_PBKDF2_ITERATIONS = 600_000
_LEEWAY_SECONDS = 5  # 容忍前后端时钟微小漂移
_ACCESS_TOKEN_TYPE = "access"


# ------------------------------ 密码 ------------------------------


def hash_password(password: str) -> str:
    """返回 `pbkdf2_sha256$轮数$盐$摘要`（盐与摘要均为 base64url）。"""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS
    )
    return "$".join(
        [
            _PBKDF2_PREFIX,
            str(_PBKDF2_ITERATIONS),
            base64.urlsafe_b64encode(salt).decode().rstrip("="),
            base64.urlsafe_b64encode(digest).decode().rstrip("="),
        ]
    )


def verify_password(password: str, encoded: str) -> bool:
    """校验密码。格式非法一律返回 False，绝不抛异常泄漏实现细节。"""
    try:
        prefix, iterations_s, salt_s, digest_s = encoded.split("$")
        if prefix != _PBKDF2_PREFIX:
            return False
        iterations = int(iterations_s)
        salt = _b64decode(salt_s)
        expected = _b64decode(digest_s)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def password_needs_rehash(encoded: str) -> bool:
    """轮数低于当前策略时返回 True（登录成功后静默升级）。"""
    try:
        prefix, iterations_s, _, _ = encoded.split("$")
    except ValueError:
        return True
    return prefix != _PBKDF2_PREFIX or int(iterations_s) < _PBKDF2_ITERATIONS


def _b64decode(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded.encode())


# ------------------------------ access token ------------------------------


def create_access_token(user_id: uuid.UUID) -> tuple[str, int]:
    """签发 access token，返回 (token, expires_in 秒)。"""
    settings = get_settings()
    now = datetime.now(UTC)
    expires_in = settings.access_token_ttl_minutes * 60
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "typ": _ACCESS_TOKEN_TYPE,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in)).timestamp()),
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(payload, settings.secret_key, algorithm=_ALGORITHM)
    return token, expires_in


def decode_access_token(token: str) -> uuid.UUID:
    """解出 user_id。过期抛 AuthTokenExpired，其余非法一律 Unauthenticated。"""
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[_ALGORITHM],  # 显式白名单：挡住 alg=none
            leeway=_LEEWAY_SECONDS,
            options={"require": ["exp", "sub", "typ"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthTokenExpired() from exc
    except jwt.InvalidTokenError as exc:
        raise Unauthenticated() from exc

    if payload.get("typ") != _ACCESS_TOKEN_TYPE:
        raise Unauthenticated()
    try:
        return uuid.UUID(str(payload["sub"]))
    except (KeyError, ValueError) as exc:
        raise Unauthenticated() from exc


# ------------------------------ refresh token ------------------------------


def new_refresh_token() -> str:
    """48 字节随机串。长度足够，无需慢哈希即可抗离线暴力。"""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_family_id() -> uuid.UUID:
    return uuid.uuid4()


def mask_email(email: str) -> str:
    """日志里只出现 `ab***@example.com`，避免日志成为邮箱泄露源。"""
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    head = local[:2] if len(local) > 2 else local[:1]
    return f"{head}***@{domain}"
