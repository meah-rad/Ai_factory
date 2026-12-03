"""M04 Day 6：模型供应商（API Key 加密存储）与用量计量流水。

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-03
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m04_providers",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column(
            "kind",
            sa.String(length=32),
            server_default=sa.text("'openai_compatible'"),
            nullable=False,
        ),
        sa.Column("base_url", sa.String(length=255), nullable=False),
        sa.Column("api_key_cipher", sa.String(length=512), nullable=False),
        sa.Column("api_key_last4", sa.String(length=8), nullable=False),
        sa.Column(
            "models",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_m04_providers"),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m04_providers_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m04_providers_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("team_id", "name", name="uq_m04_providers_team_name"),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 64", name="ck_m04_providers_name_len"
        ),
        sa.CheckConstraint(
            "kind IN ('openai_compatible')", name="ck_m04_providers_kind_valid"
        ),
        sa.CheckConstraint(
            "base_url ~ '^https?://[^\\s]+$'", name="ck_m04_providers_base_url"
        ),
    )
    op.create_index("ix_m04_providers_team_id", "m04_providers", ["team_id"])

    op.create_table(
        "m04_usage_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column(
            "prompt_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "completion_tokens",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "total_tokens", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "latency_ms", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "status", sa.String(length=8), server_default=sa.text("'ok'"), nullable=False
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m04_usage_events"),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m04_usage_events_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["provider_id"],
            ["m04_providers.id"],
            name="fk_m04_usage_events_provider_id_m04_providers",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m04_usage_events_project_id_m02_projects",
            ondelete="SET NULL",
        ),
        sa.CheckConstraint(
            "status IN ('ok', 'error')", name="ck_m04_usage_status_valid"
        ),
        sa.CheckConstraint(
            "prompt_tokens >= 0 AND completion_tokens >= 0 AND total_tokens >= 0",
            name="ck_m04_usage_tokens_non_negative",
        ),
    )
    op.create_index(
        "ix_m04_usage_team_created", "m04_usage_events", ["team_id", "created_at"]
    )
    op.create_index(
        "ix_m04_usage_provider_created",
        "m04_usage_events",
        ["provider_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_m04_usage_provider_created", table_name="m04_usage_events")
    op.drop_index("ix_m04_usage_team_created", table_name="m04_usage_events")
    op.drop_table("m04_usage_events")
    op.drop_index("ix_m04_providers_team_id", table_name="m04_providers")
    op.drop_table("m04_providers")
