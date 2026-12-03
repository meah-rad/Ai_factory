"""M05 Day 10：Skill 中心（SKILL.md 版本与团队启停）。

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-04

设计说明
--------
- 一个团队内 `slug`（= SKILL.md 的 `key`）唯一；版本内容不可变，只能追加。
- `current_version` 指向正在生效的版本，Agent 绑定时解析它。
- 不建删除路径：团队只能停用 Skill，历史与既有绑定都不会悬空。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m05_skills",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("team_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "category",
            sa.String(length=64),
            server_default=sa.text("'general'"),
            nullable=False,
        ),
        sa.Column(
            "description",
            sa.String(length=400),
            server_default=sa.text("''"),
            nullable=False,
        ),
        sa.Column(
            "enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "current_version", sa.Integer(), server_default=sa.text("1"), nullable=False
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_m05_skills"),
        sa.ForeignKeyConstraint(
            ["team_id"],
            ["m01_teams.id"],
            name="fk_m05_skills_team_id_m01_teams",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m05_skills_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("team_id", "slug", name="uq_m05_skills_team_slug"),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 120", name="ck_m05_skills_name_len"
        ),
        sa.CheckConstraint(
            "slug ~ '^[a-z][a-z0-9-]{1,63}$'", name="ck_m05_skills_slug_pattern"
        ),
        sa.CheckConstraint("current_version >= 1", name="ck_m05_skills_version_positive"),
    )
    op.create_index("ix_m05_skills_team_category", "m05_skills", ["team_id", "category"])

    op.create_table(
        "m05_skill_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("skill_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "manifest",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m05_skill_versions"),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["m05_skills.id"],
            name="fk_m05_skill_versions_skill_id_m05_skills",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m05_skill_versions_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "skill_id", "version", name="uq_m05_skill_versions_skill_version"
        ),
        sa.UniqueConstraint(
            "skill_id", "checksum", name="uq_m05_skill_versions_skill_checksum"
        ),
        sa.CheckConstraint(
            "version >= 1", name="ck_m05_skill_versions_version_positive"
        ),
        sa.CheckConstraint(
            "length(checksum) = 64", name="ck_m05_skill_versions_checksum_len"
        ),
    )
    op.create_index(
        "ix_m05_skill_versions_skill", "m05_skill_versions", ["skill_id", "version"]
    )


def downgrade() -> None:
    op.drop_index("ix_m05_skill_versions_skill", table_name="m05_skill_versions")
    op.drop_table("m05_skill_versions")
    op.drop_index("ix_m05_skills_team_category", table_name="m05_skills")
    op.drop_table("m05_skills")
