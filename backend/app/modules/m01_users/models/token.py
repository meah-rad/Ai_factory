"""Refresh Token 表（M01）。

为什么必须落库：JWT 本身不可撤销。要让「登出」「轮换」真正生效，refresh token 必须能被服务端否定，
所以库里存的是它的 **SHA-256 摘要**（token 是 48 字节随机串，熵足够，不需要加盐慢哈希）。

轮换与复用检测：
- 每次 `refresh` 都签发新 token，并把旧行标记 `revoked_at` + `replaced_by`。
- 拿一个已 revoked 的 token 来刷新 = 泄露信号 → 整条 family 全部撤销（复用检测）。
- `family_id` 表示「一次登录产生的 token 链」，撤销粒度按 family。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin


class RefreshToken(Base, TimestampMixin):
    __tablename__ = "m01_refresh_tokens"
    __table_args__ = (
        Index("ix_m01_refresh_tokens_family_id", "family_id"),
        Index("ix_m01_refresh_tokens_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("m01_users.id", ondelete="CASCADE"), nullable=False
    )
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    # 只留排查所需的最小信息：浏览器串（截断）与 IP 摘要，不存完整 UA/IP
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
