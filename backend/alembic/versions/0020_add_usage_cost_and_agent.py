"""add usage cost and agent snapshot to m04_usage_events

Revision ID: 0020
Revises: 0019
Create Date: 2026-12-07

Day 21：调用记录要能回答“这次调用花了多少钱、是哪个 Agent 花的”。
成本在写入时按 Provider.models 里的单价快照计算，之后改价不影响历史账单。
agent_id/agent_name 是 M03 的快照，M04 不反向依赖 M03，因此不建外键。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "m04_usage_events",
        sa.Column("agent_id", sa.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        "m04_usage_events",
        sa.Column("agent_name", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "m04_usage_events",
        sa.Column(
            "cost_usd",
            sa.Numeric(precision=14, scale=6),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.create_check_constraint(
        "ck_m04_usage_cost_non_negative", "m04_usage_events", "cost_usd >= 0"
    )
    op.create_index(
        "ix_m04_usage_project_created",
        "m04_usage_events",
        ["project_id", "created_at"],
    )
    op.create_index(
        "ix_m04_usage_model_created",
        "m04_usage_events",
        ["model", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_m04_usage_model_created", table_name="m04_usage_events")
    op.drop_index("ix_m04_usage_project_created", table_name="m04_usage_events")
    op.drop_constraint(
        "ck_m04_usage_cost_non_negative", "m04_usage_events", type_="check"
    )
    op.drop_column("m04_usage_events", "cost_usd")
    op.drop_column("m04_usage_events", "agent_name")
    op.drop_column("m04_usage_events", "agent_id")
