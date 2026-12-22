"""Host-only platform role administration: python -m app.platform.superadmin grant UUID."""
import argparse
import asyncio
import uuid

from app.core.db import dispose_engine, transaction
from app.modules.m01_users.models.audit import AuditLog
from app.modules.m01_users.models.locale import Locale  # noqa: F401 - FK metadata
from app.modules.m01_users.models.team import Team  # noqa: F401 - FK metadata
from app.modules.m01_users.models.user import User


async def change_role(user_id: uuid.UUID, grant: bool) -> None:
    async with transaction() as session:
        user = await session.get(User, user_id, with_for_update=True)
        if user is None or (grant and not user.is_active):
            raise SystemExit("用户不存在或已停用")
        action = "grant" if grant else "revoke"
        user.is_superadmin = grant
        session.add(AuditLog(
            action=f"superadmin.{action}", method="CLI", path="app.platform.superadmin",
            status_code=200, detail={"target_user_id": str(user_id)},
        ))
    print(f"superadmin.{action}: {user_id}")


async def main() -> None:
    parser = argparse.ArgumentParser(description="授予或撤回平台总览权限（仅限服务器运维）")
    parser.add_argument("action", choices=("grant", "revoke"))
    parser.add_argument("user_id", type=uuid.UUID)
    args = parser.parse_args()
    try:
        await change_role(args.user_id, args.action == "grant")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
