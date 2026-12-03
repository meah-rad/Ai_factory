"""M04：供应商可选的固定地址（resolve_ips）。

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-03

为什么需要
----------
第三方 OpenAI 兼容网关常见「域名解析到不可达节点」：`api.a6api.vip` 今天解析到
`183.192.65.101`（TCP 443 直接被丢包），而实际可用的节点是 `172.80.127.126`。
DNS 不由我们控制，但可用节点的 IP 相对稳定，所以允许在供应商配置里固定地址 ——
语义等价于给这个域名写一条 hosts 记录，SNI 与 Host 头仍然是原始域名。
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "m04_providers",
        sa.Column("resolve_ips", sa.String(length=255), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("m04_providers", "resolve_ips")
