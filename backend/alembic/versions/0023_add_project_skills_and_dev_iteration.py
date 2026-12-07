"""Day 24/25：项目 Skill 绑定与开发迭代上下文。

- `m05_project_skills`：项目级 Skill 绑定，支持固定版本与启停。
- `m03_dev_runs`：记录需求版本、基线提交、Skill 快照与是否增量。
- `m03_dev_steps`：记录每一步的真实开始/结束时间，供过程可视化。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "m05_project_skills",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "skill_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("pinned_version", sa.Integer(), nullable=True),
        sa.Column(
            "enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "created_by",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["m02_projects.id"],
            name="fk_m05_project_skills_project_id_m02_projects",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["m05_skills.id"],
            name="fk_m05_project_skills_skill_id_m05_skills",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["m01_users.id"],
            name="fk_m05_project_skills_created_by_m01_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_m05_project_skills"),
        sa.UniqueConstraint(
            "project_id", "skill_id", name="uq_m05_project_skills_project_skill"
        ),
        sa.CheckConstraint(
            "pinned_version IS NULL OR pinned_version >= 1",
            name="ck_m05_project_skills_pinned_positive",
        ),
    )
    op.create_index(
        "ix_m05_project_skills_project", "m05_project_skills", ["project_id"]
    )
    op.create_index("ix_m05_project_skills_skill", "m05_project_skills", ["skill_id"])

    op.add_column(
        "m03_dev_runs",
        sa.Column(
            "requirement_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.add_column(
        "m03_dev_runs",
        sa.Column("base_commit", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "m03_dev_runs",
        sa.Column(
            "skill_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "m03_dev_runs",
        sa.Column(
            "incremental",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )
    op.create_foreign_key(
        "fk_m03_dev_runs_requirement_id_m02_project_requirements",
        "m03_dev_runs",
        "m02_project_requirements",
        ["requirement_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_m03_dev_runs_requirement_id", "m03_dev_runs", ["requirement_id"]
    )

    op.add_column(
        "m03_dev_steps",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "m03_dev_steps",
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("m03_dev_steps", "finished_at")
    op.drop_column("m03_dev_steps", "started_at")

    op.drop_index("ix_m03_dev_runs_requirement_id", table_name="m03_dev_runs")
    op.drop_constraint(
        "fk_m03_dev_runs_requirement_id_m02_project_requirements",
        "m03_dev_runs",
        type_="foreignkey",
    )
    op.drop_column("m03_dev_runs", "incremental")
    op.drop_column("m03_dev_runs", "skill_snapshot")
    op.drop_column("m03_dev_runs", "base_commit")
    op.drop_column("m03_dev_runs", "requirement_id")

    op.drop_index("ix_m05_project_skills_skill", table_name="m05_project_skills")
    op.drop_index("ix_m05_project_skills_project", table_name="m05_project_skills")
    op.drop_table("m05_project_skills")
