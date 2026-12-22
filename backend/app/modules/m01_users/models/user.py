"""用户表（M01）。

设计要点：
- 邮箱唯一且**在入库前统一小写**（service 负责），因此唯一约束可以直接建在 `email` 上，
  不需要 `lower(email)` 表达式索引 —— 少一个隐式规则，SQL 更好懂。
- `locale` 外键指向语言注册表（ADR-015）：用户可以选注册表里任何一个启用语言，加语言不用改表。
- 密码只存哈希（`pbkdf2_sha256$轮数$盐$摘要`），字段长度留足，永远不存明文也存不下原文。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin


class User(Base, TimestampMixin):
    __tablename__ = "m01_users"
    __table_args__ = (
        # 宽松邮箱校验：挡住「不是邮箱」的脏值即可，真正的可达性由发信环节验证。
        CheckConstraint(
            r"email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'", name="email_format"
        ),
        CheckConstraint(
            "char_length(display_name) BETWEEN 1 AND 64", name="display_name_len"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    locale: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("m01_locales.code"),
        nullable=False,
        server_default=text("'zh-CN'"),
    )
    is_superadmin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
