"""语言注册表的数据访问（仅 M01 内部使用，跨模块禁止 import）。"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m01_users.models.locale import Locale, PlatformSetting

DEFAULT_LOCALE_SETTING = "default_locale"


async def list_locales(session: AsyncSession, *, active_only: bool = True) -> Sequence[Locale]:
    stmt = select(Locale).order_by(Locale.sort_order, Locale.code)
    if active_only:
        stmt = stmt.where(Locale.is_active.is_(True))
    return (await session.execute(stmt)).scalars().all()


async def get_locale(session: AsyncSession, code: str) -> Locale | None:
    return await session.get(Locale, code)


async def get_setting(session: AsyncSession, key: str) -> dict | None:
    row = await session.get(PlatformSetting, key)
    return None if row is None else row.value
