"""M02 项目管理中心：项目是一切资源的归属容器。

三张表的分工：
- `m02_projects`：项目主表，`team_id` 是租户隔离的落点；
- `m02_project_requirements`：需求/PRD 的**只追加**版本栈（迭代不是改写历史，而是追加新版本）；
- `m02_project_configs`：项目级键值配置（模型、Skill 绑定、构建参数），值为 JSONB。

删除是软删除（`deleted_at`）：M06 的 Git 仓库与 M08 的镜像都以 project_id 命名，
硬删除会让这些外部资源变成孤儿。`slug` 的唯一性只在未删除的行之间成立，
所以用「部分唯一索引」而不是普通唯一约束 —— 删掉的项目不应该永久占用一个好名字。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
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
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin

PROJECT_STATUSES = ("draft", "active", "archived")
REQUIREMENT_SOURCES = ("user", "agent", "import")
PROJECT_MEMBER_ROLES = ("editor", "viewer")


class Project(Base, TimestampMixin):
    __tablename__ = "m02_projects"
    __table_args__ = (
        CheckConstraint("char_length(name) BETWEEN 1 AND 80", name="name_len"),
        CheckConstraint(
            r"slug ~ '^[a-z0-9]([a-z0-9-]{1,62}[a-z0-9])?$'", name="slug_format"
        ),
        CheckConstraint(
            "status IN ('draft', 'active', 'archived')", name="status_valid"
        ),
        CheckConstraint("char_length(description) <= 4000", name="description_len"),
        # 软删除后 slug 可以被重新使用，所以唯一性只约束「还活着」的行
        Index(
            "uq_m02_projects_team_slug",
            "team_id",
            "slug",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_m02_projects_team_status", "team_id", "status"),
        Index("ix_m02_projects_team_created", "team_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_teams.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # 需求/PRD/代码注释使用的语言（ADR-015）
    locale: Mapped[str] = mapped_column(
        String(16),
        ForeignKey("m01_locales.code"),
        nullable=False,
        server_default=text("'zh-CN'"),
    )
    # 生成的应用要产出的语言列表，元素必须都在 m01_locales 里（service 层校验）
    locales: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'draft'")
    )
    tech_stack: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    git_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ProjectRequirement(Base):
    """需求 / PRD 的版本栈：只追加，永不改写。

    为什么不是「一列 description 反复覆盖」：Day 12 之后每一轮迭代都要能回答
    「当初给的是什么需求、AI 据此产出了什么」，而 Coder 的上下文里必须能引用
    `version=3` 的原始需求。覆盖式写入会永久丢掉这个证据链。
    """

    __tablename__ = "m02_project_requirements"
    __table_args__ = (
        UniqueConstraint("project_id", "version"),
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "source IN ('user', 'agent', 'import')", name="source_valid"
        ),
        CheckConstraint("char_length(raw_text) BETWEEN 1 AND 20000", name="raw_text_len"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m02_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    # Planner 产出的 PRD；用户刚提交需求时还是 null
    prd: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    source: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default=text("'user'")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class ProjectMember(Base):
    """项目级成员白名单（Day 20）。

    语义：**项目一旦有成员行，非 owner/admin 的团队成员只能看到被列出的项目**；
    没有成员行的项目仍按团队角色可见（向后兼容）。项目角色只做收窄：
    `viewer` 只能读，`editor` 可读写；团队角色仍然是上限（例如团队 viewer 即使被
    设为项目 editor，也不能写）。
    """

    __tablename__ = "m02_project_members"
    __table_args__ = (
        CheckConstraint(
            "role IN ('editor', 'viewer')", name="role_valid"
        ),
        Index("ix_m02_project_members_user", "user_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m02_projects.id", ondelete="CASCADE"),
        primary_key=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    role: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=text("'viewer'")
    )
    added_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class ProjectConfig(Base, TimestampMixin):
    """项目级配置：`key` 用点分命名（`model.default`、`build.args`）。

    不建强类型列，是因为 M04 的模型选择、M05 的 Skill 绑定、M08 的构建参数
    会持续增加类型；每加一种配置就 ALTER TABLE 一次不值得。
    """

    __tablename__ = "m02_project_configs"
    __table_args__ = (
        UniqueConstraint("project_id", "key"),
        CheckConstraint("char_length(key) BETWEEN 1 AND 64", name="key_len"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m02_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[Any] = mapped_column(JSONB, nullable=True)
