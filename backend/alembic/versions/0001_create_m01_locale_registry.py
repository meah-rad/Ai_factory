"""create m01_locales and m01_platform_settings, seed zh-CN/en/vi

Revision ID: 0001
Revises:
Create Date: 2026-12-02

ADR-015：语言清单是数据不是代码。种子只放首发三种语言；
以后加语言是 INSERT，不是新迁移。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "m01_locales",
        sa.Column("code", sa.String(length=16), nullable=False),
        sa.Column("native_name", sa.String(length=64), nullable=False),
        sa.Column("english_name", sa.String(length=64), nullable=False),
        sa.Column(
            "direction", sa.String(length=3), server_default="ltr", nullable=False
        ),
        sa.Column("fallback_code", sa.String(length=16), nullable=True),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column(
            "sort_order", sa.Integer(), server_default=sa.text("100"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "code ~ '^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$'", name="code_bcp47"
        ),
        sa.CheckConstraint("direction IN ('ltr', 'rtl')", name="direction_valid"),
        sa.CheckConstraint("sort_order >= 0", name="sort_order_non_negative"),
        sa.ForeignKeyConstraint(
            ["fallback_code"],
            ["m01_locales.code"],
            name="fk_m01_locales_fallback_code_m01_locales",
        ),
        sa.PrimaryKeyConstraint("code", name="pk_m01_locales"),
    )

    op.create_table(
        "m01_platform_settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column(
            "value", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("key", name="pk_m01_platform_settings"),
    )

    # ---------------- 种子：首发三语（ADR-015 §3.1）----------------
    # 回退关系：zh-CN（默认，无回退）← en ← vi。
    # 越南语缺词时先退英文、再退中文，因为越南语用户更可能读懂英文。
    op.execute(
        sa.text(
            """
            INSERT INTO m01_locales
                (code, native_name, english_name, direction, fallback_code, sort_order)
            VALUES
                ('zh-CN', '简体中文', 'Chinese (Simplified)', 'ltr', NULL, 10),
                ('en',    'English',  'English',              'ltr', 'zh-CN', 20),
                ('vi',    'Tiếng Việt', 'Vietnamese',         'ltr', 'en', 30)
            """
        )
    )
    op.execute(
        sa.text(
            """
            INSERT INTO m01_platform_settings (key, value)
            VALUES ('default_locale', '{"code": "zh-CN"}'::jsonb)
            """
        )
    )


def downgrade() -> None:
    op.drop_table("m01_platform_settings")
    op.drop_table("m01_locales")
