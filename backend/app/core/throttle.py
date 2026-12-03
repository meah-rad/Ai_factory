"""登录失败限流（API_CONVENTIONS.md §12）。

按「邮箱 + IP」计数，窗口 = `LOGIN_LOCK_MINUTES`；成功登录清零。
Redis 不可用时**放行**（fail-open）：登录是可用性关键路径，宁可短暂失去限流也不要全员登不进来；
代价是 Redis 故障期间可被暴力破解，因此 Redis 探活已在 /health 里暴露。
"""

from __future__ import annotations

import hashlib

from app.core.logging import get_logger
from app.core.redis import get_redis

logger = get_logger(__name__)

_PREFIX = "auth:fail"


def _key(email: str, ip: str) -> str:
    digest = hashlib.sha256(f"{email.lower()}|{ip}".encode()).hexdigest()[:32]
    return f"{_PREFIX}:{digest}"


async def register_failure(*, email: str, ip: str, window_seconds: int) -> int:
    """记一次失败，返回当前失败次数。"""
    try:
        redis = get_redis()
        key = _key(email, ip)
        count = int(await redis.incr(key))
        if count == 1:
            await redis.expire(key, window_seconds)
        return count
    except Exception:  # noqa: BLE001 - 限流不可用不能挡住登录
        logger.warning("throttle_unavailable", extra={"op": "register_failure"})
        return 0


async def failure_state(*, email: str, ip: str) -> tuple[int, int]:
    """返回 (当前失败次数, 剩余锁定秒数)。"""
    try:
        redis = get_redis()
        key = _key(email, ip)
        count = int(await redis.get(key) or 0)
        ttl = int(await redis.ttl(key) or 0)
        return count, max(ttl, 0)
    except Exception:  # noqa: BLE001
        return 0, 0


async def clear(*, email: str, ip: str) -> None:
    try:
        await get_redis().delete(_key(email, ip))
    except Exception:  # noqa: BLE001
        logger.warning("throttle_unavailable", extra={"op": "clear"})
