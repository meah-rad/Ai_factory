"""Host-only platform role administration: python -m app.platform.superadmin grant UUID."""
import argparse
import asyncio
import os
import uuid

from pydantic import ValidationError

from app.core.config import get_settings
from app.core.db import dispose_engine, transaction
from app.core.security import hash_password
from app.modules.m01_users.models.audit import AuditLog
from app.modules.m01_users.models.locale import Locale  # noqa: F401 - FK metadata
from app.modules.m01_users.models.team import Team  # noqa: F401 - FK metadata
from app.modules.m01_users.models.user import User
from app.modules.m01_users.repo import user_repo
from app.modules.m01_users.schemas.auth import RegisterIn
from app.modules.m01_users.service import auth_service, locale_service


async def bootstrap() -> None:
    """Create a new operator once. An existing email is never evidence of ownership."""
    email = auth_service.normalize_email(os.getenv("SUPERADMIN_EMAIL", ""))
    password = os.getenv("SUPERADMIN_PASSWORD", "")
    if not email and not password:
        return
    if not email or not password.strip():
        raise SystemExit("请同时配置 SUPERADMIN_EMAIL 和 SUPERADMIN_PASSWORD，或将两项留空")
    minimum = max(12, get_settings().password_min_length)
    if not minimum <= len(password) <= 128:
        raise SystemExit(f"SUPERADMIN_PASSWORD 长度须为 {minimum}–128 位")
    name = os.getenv("SUPERADMIN_DISPLAY_NAME", "").strip() or "平台管理员"
    try:
        RegisterIn(email=email, password=password, display_name=name)
    except ValidationError:
        # Never log Pydantic's input_value: it can contain the initial password.
        raise SystemExit("请检查 SUPERADMIN_EMAIL 格式和 SUPERADMIN_DISPLAY_NAME（最多 64 字符）") from None

    async with transaction() as session:
        existing = await user_repo.get_by_email(session, email)
        if existing is not None:
            if not existing.is_active or not existing.is_superadmin:
                raise SystemExit("SUPERADMIN_EMAIL 已被普通或停用账号使用；请更换邮箱或清空初始化配置")
            print("superadmin.bootstrap: 已初始化，保留原密码和权限")
            return
        user = await user_repo.create(
            session, email=email, display_name=name, password_hash=hash_password(password),
            locale=await locale_service.default_locale(),
        )
        user.is_superadmin = True
        session.add(AuditLog(
            action="superadmin.bootstrap", method="CLI", path="app.platform.superadmin",
            status_code=200, detail={"target_user_id": str(user.id)},
        ))
    print(f"superadmin.bootstrap: 已创建 {user.id}")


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
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("bootstrap", help="从启动环境初始化平台超管")
    for action in ("grant", "revoke"):
        commands.add_parser(action).add_argument("user_id", type=uuid.UUID)
    args = parser.parse_args()
    try:
        if args.action == "bootstrap":
            await bootstrap()
        else:
            await change_role(args.user_id, args.action == "grant")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
