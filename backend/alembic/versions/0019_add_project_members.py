"""add m02_project_members for project-level ACL (Day 20)

项目级白名单：项目有成员行时，非 owner/admin 只能访问被列出的项目。
没有成员行的项目保持原团队可见性，迁移是纯增量、向后兼容。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m02_project_members",
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "role", sa.String(length=16), nullable=False, server_default=sa.text("'viewer'")
        ),
        sa.Column("added_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "role IN ('editor', 'viewer')", name="ck_m02_project_members_role_valid"
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m02_project_members_project_id_m02_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["m01_users.id"],
            name="fk_m02_project_members_user_id_m01_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["added_by"],
            ["m01_users.id"],
            name="fk_m02_project_members_added_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint(
            "project_id", "user_id", name="pk_m02_project_members"
        ),
    )
    op.create_index(
        "ix_m02_project_members_user", "m02_project_members", ["user_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_m02_project_members_user", table_name="m02_project_members")
    op.drop_table("m02_project_members")
