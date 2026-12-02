"""语言注册表与平台设置的 ORM 表（ADR-015）。

设计要点：
- `m01_locales` 是「支持哪些语言」的唯一事实来源。代码里不写死语言清单，
  加语言 = 插一行 + 一份词典。
- `m01_platform_settings` 存 `default_locale` 等平台级设置，避免把默认语言变成常量。
"""

from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin

# BCP-47 的宽松校验：语言(2-8) + 若干子标签。比完整 ABNF 宽松，够挡住 `en_US`/`zh cn` 这类脏值。
_LOCALE_CODE_PATTERN = r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$"


class Locale(Base, TimestampMixin):
    __tablename__ = "m01_locales"
    __table_args__ = (
        CheckConstraint(f"code ~ '{_LOCALE_CODE_PATTERN}'", name="code_bcp47"),
        CheckConstraint("direction IN ('ltr', 'rtl')", name="direction_valid"),
        CheckConstraint("sort_order >= 0", name="sort_order_non_negative"),
    )

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    native_name: Mapped[str] = mapped_column(String(64), nullable=False)
    english_name: Mapped[str] = mapped_column(String(64), nullable=False)
    direction: Mapped[str] = mapped_column(
        String(3), nullable=False, server_default="ltr"
    )
    # 回退语言：本语言缺译文时先退到这里，再退到平台默认（ADR-015 §3.2 回退链）
    fallback_code: Mapped[str | None] = mapped_column(
        String(16), ForeignKey("m01_locales.code"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, server_default="100")


class PlatformSetting(Base, TimestampMixin):
    __tablename__ = "m01_platform_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
