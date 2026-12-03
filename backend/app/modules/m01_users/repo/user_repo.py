"""用户仓储：只做查询/写入，不开事务、不判权限。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m01_users.models.user import User


async def get_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await session.get(User, user_id)


async def get_by_email(session: AsyncSession, email: str) -> User | None:
    stmt = select(User).where(User.email == email)
    return (await session.execute(stmt)).scalar_one_or_none()


async def create(
    session: AsyncSession,
    *,
    email: str,
    password_hash: str,
    display_name: str,
    locale: str,
) -> User:
    user = User(
        email=email,
        password_hash=password_hash,
        display_name=display_name,
        locale=locale,
    )
    session.add(user)
    await session.flush()  # 拿到数据库生成的 id / created_at
    return user


async def set_password_hash(
    session: AsyncSession, user_id: uuid.UUID, password_hash: str
) -> None:
    await session.execute(
        update(User).where(User.id == user_id).values(password_hash=password_hash)
    )


async def touch_last_login(
    session: AsyncSession, user_id: uuid.UUID, when: datetime
) -> None:
    await session.execute(
        update(User).where(User.id == user_id).values(last_login_at=when)
    )
