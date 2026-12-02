"""ORM 基类与通用列约定（ARCHITECTURE.md §5.1）。

只放**跨模块共享**的声明式基础：
- `Base`：统一 metadata 与约束命名规则（Alembic 自动生成迁移依赖它稳定）。
- `TimestampMixin`：`created_at` / `updated_at` 的默认值与行为。

表定义本身属于各模块的 `models/`，不放在 core。
"""

from __future__ import annotations

from datetime import datetime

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


class TimestampMixin:
    """`created_at` 必填；`updated_at` 由 ORM 在 UPDATE 时刷新（DB 侧不设触发器）。"""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, onupdate=func.now()
    )
