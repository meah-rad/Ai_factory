"""M08 Day 15：发布中心镜像构建记录。

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m08_images",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("tag", sa.String(length=160), nullable=False),
        sa.Column("commit_sha", sa.String(length=64), nullable=True),
        sa.Column("dockerfile", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("build_log", sa.Text(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("image_id", sa.String(length=128), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("version >= 1", name="ck_m08_images_version_positive"),
        sa.CheckConstraint(
            "status IN ('pending', 'building', 'succeeded', 'failed', 'cancelled')",
            name="ck_m08_images_status",
        ),
        sa.CheckConstraint("size_bytes >= 0", name="ck_m08_images_size_non_negative"),
        sa.CheckConstraint("duration_ms >= 0", name="ck_m08_images_duration_non_negative"),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m08_images_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m08_images_project_id_m02_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m08_images_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m08_images"),
        sa.UniqueConstraint("project_id", "version", name="uq_m08_images_project_version"),
        sa.UniqueConstraint("tag", name="uq_m08_images_tag"),
    )
    op.create_index("ix_m08_images_project_created", "m08_images", ["project_id", "created_at"])
    op.create_index("ix_m08_images_team_created", "m08_images", ["team_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_m08_images_team_created", table_name="m08_images")
    op.drop_index("ix_m08_images_project_created", table_name="m08_images")
    op.drop_table("m08_images")
