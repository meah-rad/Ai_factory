"""Day 22：模板中心表。

Revision ID: 0021
Revises: 0020
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m10_templates",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "team_id", postgresql.UUID(as_uuid=True), nullable=False
        ),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "name_i18n",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "description_i18n",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "category", sa.String(length=64), server_default="general", nullable=False
        ),
        sa.Column(
            "tech_stack",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("repo_ref", sa.String(length=255), nullable=True),
        sa.Column(
            "skills",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "files",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "is_builtin", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "key ~ '^[a-z][a-z0-9-]{1,63}$'", name="ck_m10_templates_key_pattern"
        ),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 120", name="ck_m10_templates_name_len"
        ),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m10_templates_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m10_templates_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m10_templates"),
        sa.UniqueConstraint("team_id", "key", name="uq_m10_templates_team_key"),
    )
    op.create_index(
        "ix_m10_templates_team_category",
        "m10_templates",
        ["team_id", "category"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_m10_templates_team_category", table_name="m10_templates")
    op.drop_table("m10_templates")
