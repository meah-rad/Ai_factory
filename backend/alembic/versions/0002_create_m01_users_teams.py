"""M01 Day 3：用户、团队、成员关系、refresh token。

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-03

手写而非 autogenerate 的原因：约束名依赖 naming_convention，autogenerate 在
`server_default` 与 CheckConstraint 上容易漏；手写后由 `alembic check` 反向核对模型，
两边的偏差会在自检里直接报出来。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m01_users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("display_name", sa.String(length=64), nullable=False),
        sa.Column(
            "locale",
            sa.String(length=16),
            server_default=sa.text("'zh-CN'"),
            nullable=False,
        ),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            r"email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'", name="ck_m01_users_email_format"
        ),
        sa.CheckConstraint(
            "char_length(display_name) BETWEEN 1 AND 64",
            name="ck_m01_users_display_name_len",
        ),
        sa.ForeignKeyConstraint(
            ["locale"], ["m01_locales.code"], name="fk_m01_users_locale_m01_locales"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m01_users"),
        sa.UniqueConstraint("email", name="uq_m01_users_email"),
    )

    op.create_table(
        "m01_teams",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column(
            "default_locale",
            sa.String(length=16),
            server_default=sa.text("'zh-CN'"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 64", name="ck_m01_teams_name_len"
        ),
        sa.CheckConstraint(
            r"slug ~ '^[a-z0-9]([a-z0-9-]{1,62}[a-z0-9])?$'",
            name="ck_m01_teams_slug_format",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m01_teams_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["default_locale"],
            ["m01_locales.code"],
            name="fk_m01_teams_default_locale_m01_locales",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m01_teams"),
        sa.UniqueConstraint("slug", name="uq_m01_teams_slug"),
    )

    op.create_table(
        "m01_team_members",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "role", sa.String(length=16), server_default=sa.text("'member'"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "role IN ('owner', 'admin', 'member', 'viewer')",
            name="ck_m01_team_members_role_valid",
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m01_team_members_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["m01_users.id"],
            name="fk_m01_team_members_user_id_m01_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m01_team_members"),
        sa.UniqueConstraint(
            "team_id", "user_id", name="uq_m01_team_members_team_id_user_id"
        ),
    )
    op.create_index(
        "ix_m01_team_members_user_id",
        "m01_team_members",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "m01_refresh_tokens",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["m01_users.id"],
            name="fk_m01_refresh_tokens_user_id_m01_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m01_refresh_tokens"),
        sa.UniqueConstraint("token_hash", name="uq_m01_refresh_tokens_token_hash"),
    )
    op.create_index(
        "ix_m01_refresh_tokens_family_id",
        "m01_refresh_tokens",
        ["family_id"],
        unique=False,
    )
    op.create_index(
        "ix_m01_refresh_tokens_user_id",
        "m01_refresh_tokens",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_m01_refresh_tokens_user_id", table_name="m01_refresh_tokens")
    op.drop_index("ix_m01_refresh_tokens_family_id", table_name="m01_refresh_tokens")
    op.drop_table("m01_refresh_tokens")

    op.drop_index("ix_m01_team_members_user_id", table_name="m01_team_members")
    op.drop_table("m01_team_members")

    op.drop_table("m01_teams")
    op.drop_table("m01_users")
