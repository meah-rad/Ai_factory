"""数据库访问基座：异步引擎、会话工厂、连通性探活。

事务边界规则（ARCHITECTURE.md §4.3）：事务只在 service 层开启，api/repo 层不自开事务。
"""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    """惰性创建引擎（首次使用时才连库，避免 import 期副作用）。"""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.database_url,
            echo=False,
            pool_pre_ping=True,  # 连接被中间层掐断后自动重建
            pool_size=10,
            max_overflow=20,
            pool_recycle=1800,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：只读场景用。

    写操作请在 service 层用 `transaction()` 自行管理事务边界。
    """
    factory = get_session_factory()
    async with factory() as session:
        yield session


@asynccontextmanager
async def transaction() -> AsyncIterator[AsyncSession]:
    """service 层事务上下文：成功提交，异常回滚。"""
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            yield session


async def check_database() -> tuple[bool, float]:
    """探活：返回 (是否可用, 延迟毫秒)。健康检查专用，失败不抛异常。"""
    started = time.perf_counter()
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001 - 健康检查必须吞掉异常并如实报告
        return False, (time.perf_counter() - started) * 1000
    return True, (time.perf_counter() - started) * 1000


async def dispose_engine() -> None:
    """进程退出时释放连接池。"""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None
