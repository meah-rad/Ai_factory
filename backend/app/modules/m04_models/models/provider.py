"""M04 模型接入层：供应商与用量事件。

表设计要点
----------
- `m04_providers` 以 **团队** 为边界。API Key 只存密文（`api_key_cipher`）与尾 4 位
  （`api_key_last4`），出参永远不含明文 —— 明文只在调用上游前一刻解密进内存。
- `models` 存 JSONB 数组 `[{id, display_name, context_window}]`，而不是单独建表：
  模型清单由供应商决定、经常变化，且 V1.0 只用它做下拉选项与展示，不需要按模型聚合。
  真正需要聚合的是用量，所以在 `m04_usage_events` 里冗余了 `model` 字符串。
- `m04_usage_events` 是**只追加**的计量流水：一次调用一行，独立于业务表，
  方便 Day 21 按团队/项目/供应商/模型任意维度汇总。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.base import Base, TimestampMixin


class Provider(Base, TimestampMixin):
    __tablename__ = "m04_providers"
    __table_args__ = (
        UniqueConstraint("team_id", "name", name="uq_m04_providers_team_name"),
        CheckConstraint("length(name) BETWEEN 1 AND 64", name="ck_m04_providers_name_len"),
        CheckConstraint(
            "kind IN ('openai_compatible')", name="ck_m04_providers_kind_valid"
        ),
        CheckConstraint(
            "base_url ~ '^https?://[^\\s]+$'", name="ck_m04_providers_base_url"
        ),
        Index("ix_m04_providers_team_id", "team_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_teams.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(
        String(32), nullable=False, server_default="openai_compatible"
    )
    base_url: Mapped[str] = mapped_column(String(255), nullable=False)
    #: 可选的固定地址（逗号分隔的 IP）。等价于给这个域名写一条 hosts 记录：
    #: 有些第三方网关的 DNS 会解析到不可达的节点，而实际可用的节点 IP 稳定不变。
    resolve_ips: Mapped[str | None] = mapped_column(String(255), nullable=True)
    api_key_cipher: Mapped[str] = mapped_column(String(512), nullable=False)
    api_key_last4: Mapped[str] = mapped_column(String(8), nullable=False)
    models: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_users.id", ondelete="SET NULL"),
        nullable=True,
    )


class UsageEvent(Base):
    """一次模型调用的计量流水（只追加，不更新）。"""

    __tablename__ = "m04_usage_events"
    __table_args__ = (
        CheckConstraint("status IN ('ok', 'error')", name="ck_m04_usage_status_valid"),
        CheckConstraint(
            "prompt_tokens >= 0 AND completion_tokens >= 0 AND total_tokens >= 0",
            name="ck_m04_usage_tokens_non_negative",
        ),
        CheckConstraint("cost_usd >= 0", name="ck_m04_usage_cost_non_negative"),
        Index("ix_m04_usage_team_created", "team_id", "created_at"),
        Index("ix_m04_usage_provider_created", "provider_id", "created_at"),
        Index("ix_m04_usage_project_created", "project_id", "created_at"),
        Index("ix_m04_usage_model_created", "model", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_teams.id", ondelete="CASCADE"),
        nullable=False,
    )
    provider_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m04_providers.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m02_projects.id", ondelete="SET NULL"),
        nullable=True,
    )
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    #: Agent 是 M03 的概念。M04 不 import M03，只保存调用方给的快照，
    #: 这样按 Agent 聚合不需要反向依赖，Agent 改名也不影响历史记录。
    agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    agent_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    completion_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    total_tokens: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    latency_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    #: 调用发生时的估算金额（USD）。单价来自 Provider.models 的快照，
    #: 记在流水上而不是查询时现算：之后改价格不会篡改历史账单。
    cost_usd: Mapped[float] = mapped_column(
        Numeric(14, 6), nullable=False, server_default=text("0")
    )
    status: Mapped[str] = mapped_column(
        String(8), nullable=False, server_default="ok"
    )
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
