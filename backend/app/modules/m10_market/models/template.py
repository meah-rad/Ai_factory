"""M10 模板中心（Day 22，ADR-038）。

内置模板是代码常量（`service/catalog.py`），**不入库**：它们必须随版本评审。
这张表只存团队从内置模板复制出来的自定义模板，`files` 保存复制那一刻的
完整文件快照，保证以后模板升级不会悄悄改变团队已有模板。
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin


class ProjectTemplate(Base, TimestampMixin):
    __tablename__ = "m10_templates"
    __table_args__ = (
        UniqueConstraint("team_id", "key", name="uq_m10_templates_team_key"),
        CheckConstraint(
            "key ~ '^[a-z][a-z0-9-]{1,63}$'", name="ck_m10_templates_key_pattern"
        ),
        CheckConstraint(
            "length(name) BETWEEN 1 AND 120", name="ck_m10_templates_name_len"
        ),
        Index("ix_m10_templates_team_category", "team_id", "category"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m01_teams.id", ondelete="CASCADE"), nullable=False
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_i18n: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    description_i18n: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    category: Mapped[str] = mapped_column(
        String(64), nullable=False, default="general", server_default="general"
    )
    tech_stack: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    repo_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    skills: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    files: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False, default=dict)
    # 预留：内置模板不入库，但表结构保留 is_builtin 便于未来团队模板市场迁移
    is_builtin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )
