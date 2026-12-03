"""ORM 基类与通用列约定（ARCHITECTURE.md §5.1）。

只放**跨模块共享**的声明式基础：
- `Base`：统一 metadata 与约束命名规则（Alembic 自动生成迁移依赖它稳定）。
- `TimestampMixin`：`created_at` / `updated_at` 的默认值与行为。

表定义本身属于各模块的 `models/`，不放在 core。
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 约束命名规则：不显式指定名字时会退化成 PG 自动名（如 m01_locales_code_check1），
# 后续想删除/修改约束就得先猜名字。这里一次性定死。
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def utcnow() -> datetime:
    """统一的时间来源（Python 侧默认值，见 `TimestampMixin` 的说明）。"""
    return datetime.now(timezone.utc)


class TimestampMixin:
    """`created_at` / `updated_at` 由 ORM 在 Python 侧赋值。

    为什么不用 `onupdate=func.now()`（SQL 表达式）：值由数据库算出来，ORM 拿不到，
    提交后该属性处于「已过期、需要回读」状态。`expire_on_commit=False` 只能阻止
    提交时统一过期，阻止不了这种单列的过期，于是在 session 关闭后序列化模型就会抛
    `DetachedInstanceError`（Day 4 实测撞到：POST /projects 500）。
    Python 侧默认值在 flush 前就已写入对象，序列化永远不需要回读。
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=utcnow, onupdate=utcnow
    )
