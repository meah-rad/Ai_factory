"""M02 Day 4：项目、需求版本栈、项目配置。

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m02_projects",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "locale",
            sa.String(length=16),
            server_default=sa.text("'zh-CN'"),
            nullable=False,
        ),
        sa.Column(
            "locales",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            server_default=sa.text("'draft'"),
            nullable=False,
        ),
        sa.Column(
            "tech_stack",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("git_url", sa.String(length=255), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 80", name="ck_m02_projects_name_len"
        ),
        sa.CheckConstraint(
            r"slug ~ '^[a-z0-9]([a-z0-9-]{1,62}[a-z0-9])?$'",
            name="ck_m02_projects_slug_format",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'archived')",
            name="ck_m02_projects_status_valid",
        ),
        sa.CheckConstraint(
            "char_length(description) <= 4000",
            name="ck_m02_projects_description_len",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m02_projects_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["locale"],
            ["m01_locales.code"],
            name="fk_m02_projects_locale_m01_locales",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m02_projects_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m02_projects"),
    )
    # 软删除后 slug 可复用，所以是「部分唯一索引」
    op.create_index(
        "uq_m02_projects_team_slug",
        "m02_projects",
        ["team_id", "slug"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_m02_projects_team_status",
        "m02_projects",
        ["team_id", "status"],
        unique=False,
    )

    op.create_table(
        "m02_project_requirements",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False),
        sa.Column(
            "prd", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "source", sa.String(length=32), server_default=sa.text("'user'"), nullable=False
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("version >= 1", name="ck_m02_project_requirements_version_positive"),
        sa.CheckConstraint(
            "source IN ('user', 'agent', 'import')",
            name="ck_m02_project_requirements_source_valid",
        ),
        sa.CheckConstraint(
            "char_length(raw_text) BETWEEN 1 AND 20000",
            name="ck_m02_project_requirements_raw_text_len",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m02_project_requirements_project_id_m02_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m02_project_requirements_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m02_project_requirements"),
        sa.UniqueConstraint(
            "project_id", "version", name="uq_m02_project_requirements_project_id_version"
        ),
    )

    op.create_table(
        "m02_project_configs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column(
            "value", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "char_length(key) BETWEEN 1 AND 64",
            name="ck_m02_project_configs_key_len",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m02_project_configs_project_id_m02_projects",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m02_project_configs"),
        sa.UniqueConstraint(
            "project_id", "key", name="uq_m02_project_configs_project_id_key"
        ),
    )


def downgrade() -> None:
    op.drop_table("m02_project_configs")
    op.drop_table("m02_project_requirements")
    op.drop_index("ix_m02_projects_team_status", table_name="m02_projects")
    op.drop_index(
        "uq_m02_projects_team_slug",
        table_name="m02_projects",
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.drop_table("m02_projects")
