"""M10 应用市场（Day 23，ADR-039）。

一条 `m10_market_apps` 代表“某个项目被上架”。上架是可逆的（`is_active`），
删除项目会级联删除条目；部署被替换/删除时只把 `deployment_id` 置空，
市场条目本身保留，等下次重新上架。

指标（本周 UV / 周环比 / 评分）不在这里算：M10 不依赖 M11，前端把
`/market/apps` 与 M11 的 `/analytics/team` 按 project_id 合并展示。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin

MARKET_VISIBILITIES = ("team", "private")


class MarketApp(Base, TimestampMixin):
    __tablename__ = "m10_market_apps"
    __table_args__ = (
        UniqueConstraint("team_id", "project_id", name="uq_m10_market_apps_team_project"),
        CheckConstraint(
            "visibility IN ('team','private')",
            name="ck_m10_market_apps_visibility",
        ),
        Index(
            "ix_m10_market_apps_team_active",
            "team_id",
            "is_active",
            "published_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m01_teams.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("m02_projects.id", ondelete="CASCADE"), nullable=False
    )
    deployment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("m08_deployments.id", ondelete="SET NULL"), nullable=True
    )
    title_i18n: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    summary_i18n: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    cover_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    visibility: Mapped[str] = mapped_column(
        String(16), nullable=False, default="team", server_default="team"
    )
    published_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("m01_users.id", ondelete="SET NULL"), nullable=True
    )
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    view_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    install_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
