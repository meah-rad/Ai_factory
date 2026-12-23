"""团队与成员关系（M01）。

团队是 V1.0 的租户边界：所有业务表都通过 `team_id` 落到某个团队，
仓储层无条件带上 team_id 条件，跨团队一律当作「不存在」（404）。新用户最多加入一个团队。

成员关系单独成表而不是在 user 上存 `team_id`，用于表达用户与团队的一次性成员关系。
"""

from __future__ import annotations

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin

# 角色有严格强弱顺序：owner > admin > member > viewer（见 service/permissions.py）
TEAM_ROLES = ("owner", "admin", "member", "viewer")


class Team(Base, TimestampMixin):
    __tablename__ = "m01_teams"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 1 AND 64", name="name_len"),
        CheckConstraint(r"slug ~ '^[a-z0-9]([a-z0-9-]{1,62}[a-z0-9])?$'", name="slug_format"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    # slug 用于未来的应用访问域名（<slug>.apps.example.com），因此全局唯一
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    default_locale: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("m01_locales.code"),
        nullable=False,
        server_default=text("'zh-CN'"),
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )


class TeamMember(Base, TimestampMixin):
    __tablename__ = "m01_team_members"
    __table_args__ = (
        UniqueConstraint("team_id", "user_id"),
        UniqueConstraint("user_id", name="uq_m01_team_members_user_id"),
        CheckConstraint(
            "role IN ('owner', 'admin', 'member', 'viewer')", name="role_valid"
        ),
        # 「查我的团队」是每个请求都要做的事（Principal 解析），必须走索引
        Index("ix_m01_team_members_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_teams.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'member'"))
