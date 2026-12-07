"""M05 Skill 中心的表（Day 10）。

两张表：`m05_skills`（身份与当前版本）与 `m05_skill_versions`（不可变内容）。

为什么不像 Agent 那样只存文本：Skill 的正文是**注入 prompt 的原文**，必须
能回答「这次执行用的是哪一版 Skill 的哪段文字」，所以内容进版本表、带 checksum。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base, TimestampMixin


class Skill(Base, TimestampMixin):
    __tablename__ = "m05_skills"
    __table_args__ = (
        UniqueConstraint("team_id", "slug", name="uq_m05_skills_team_slug"),
        CheckConstraint("length(name) BETWEEN 1 AND 120", name="ck_m05_skills_name_len"),
        CheckConstraint(
            "slug ~ '^[a-z][a-z0-9-]{1,63}$'", name="ck_m05_skills_slug_pattern"
        ),
        CheckConstraint("current_version >= 1", name="ck_m05_skills_version_positive"),
        Index("ix_m05_skills_team_category", "team_id", "category"),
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
    # slug = SKILL.md 的 key：Agent 绑定、项目绑定都用它，跨库可读
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="general", server_default="general")
    description: Mapped[str] = mapped_column(String(400), nullable=False, default="", server_default="")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )

    versions: Mapped[list["SkillVersion"]] = relationship(
        back_populates="skill",
        lazy="selectin",
        order_by="SkillVersion.version",
        cascade="all, delete-orphan",
    )


class SkillVersion(Base):
    __tablename__ = "m05_skill_versions"
    __table_args__ = (
        UniqueConstraint("skill_id", "version", name="uq_m05_skill_versions_skill_version"),
        # 同一 Skill 的相同内容只允许存在一版：重复发布没有审计价值，只会让版本号虚高
        UniqueConstraint("skill_id", "checksum", name="uq_m05_skill_versions_skill_checksum"),
        CheckConstraint("version >= 1", name="ck_m05_skill_versions_version_positive"),
        CheckConstraint("length(checksum) = 64", name="ck_m05_skill_versions_checksum_len"),
        Index("ix_m05_skill_versions_skill", "skill_id", "version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m05_skills.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    # front-matter 解析结果（key/name/category/tags/tools/semver 都在这里）
    manifest: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    # 完整 SKILL.md 原文：导出的就是它，不需要再拼
    content: Mapped[str] = mapped_column(Text, nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()"), nullable=False
    )

    skill: Mapped[Skill] = relationship(back_populates="versions")


__all__ = ["ProjectSkill", "Skill", "SkillVersion"]


class ProjectSkill(Base, TimestampMixin):
    """项目与 Skill 的绑定（Day 25）。

    绑定默认跟随 Skill 的当前版本；`pinned_version` 用于把项目锁在某个已审计的
    版本上。运行时用 `skill_snapshot` 记录实际注入的版本，之后重新发布 Skill
    不会改变历史运行的解读。
    """

    __tablename__ = "m05_project_skills"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "skill_id", name="uq_m05_project_skills_project_skill"
        ),
        CheckConstraint(
            "pinned_version IS NULL OR pinned_version >= 1",
            name="ck_m05_project_skills_pinned_positive",
        ),
        Index("ix_m05_project_skills_project", "project_id"),
        Index("ix_m05_project_skills_skill", "skill_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m02_projects.id", ondelete="CASCADE"), nullable=False
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m05_skills.id", ondelete="CASCADE"), nullable=False
    )
    pinned_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )
