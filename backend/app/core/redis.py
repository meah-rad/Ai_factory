"""Redis 客户端：仅承担 3 类用途（ARCHITECTURE.md ADR-05）。

1. Celery broker / result backend
2. 短期缓存与分布式锁
3. SSE 日志 pub/sub

注意：Redis 不是事实来源。任何丢了不可恢复的数据必须落 PostgreSQL。
"""

from __future__ import annotations

import time

import redis.asyncio as aioredis

from app.core.config import get_settings

_client: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis:
    """惰性创建客户端（decode_responses=True，业务层直接拿到 str）。"""
    global _client
    if _client is None:
        settings = get_settings()
        _client = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
            health_check_interval=30,
        )
    return _client


async def check_redis() -> tuple[bool, float]:
    """探活：返回 (是否可用, 延迟毫秒)。"""
    started = time.perf_counter()
    try:
        await get_redis().ping()
    except Exception:  # noqa: BLE001 - 健康检查必须吞掉异常并如实报告
        return False, (time.perf_counter() - started) * 1000
    return True, (time.perf_counter() - started) * 1000


async def close_redis() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
    _client = None
