"""Server-only initialization must not promote or reset an existing account."""
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.security import verify_password
from app.platform import superadmin as admin


@pytest.fixture
def bootstrap(monkeypatch):
    monkeypatch.setenv("SUPERADMIN_EMAIL", " Demo@Example.test ")
    monkeypatch.setenv("SUPERADMIN_PASSWORD", "test-only-initial-pw")
    monkeypatch.delenv("SUPERADMIN_DISPLAY_NAME", raising=False)
    monkeypatch.setattr(admin, "get_settings", lambda: SimpleNamespace(password_min_length=8))
    session = Mock()

    @asynccontextmanager
    async def tx():
        yield session

    monkeypatch.setattr(admin, "transaction", tx)
    monkeypatch.setattr(admin.locale_service, "default_locale", AsyncMock(return_value="en"))
    monkeypatch.setattr(admin.user_repo, "get_by_email", AsyncMock(return_value=None))
    monkeypatch.setattr(admin.user_repo, "create", AsyncMock(return_value=SimpleNamespace(id=uuid4())))
    return session


@pytest.mark.anyio
async def test_create_once(bootstrap, monkeypatch):
    monkeypatch.setenv("SUPERADMIN_DISPLAY_NAME", "Platform Operator")
    await admin.bootstrap()
    created = admin.user_repo.create.return_value
    fields = admin.user_repo.create.await_args.kwargs
    assert created.is_superadmin and fields["display_name"] == "Platform Operator"
    assert fields["email"] == "demo@example.test" and fields["locale"] == "en"
    assert verify_password("test-only-initial-pw", fields["password_hash"])
    assert bootstrap.add.call_args.args[0].detail == {"target_user_id": str(created.id)}
    created.is_active = True
    admin.user_repo.get_by_email.return_value = created
    monkeypatch.setenv("SUPERADMIN_PASSWORD", "new-value-not-applied")
    await admin.bootstrap()
    admin.user_repo.create.assert_awaited_once()
    bootstrap.add.assert_called_once()
    assert not hasattr(created, "password_hash")


@pytest.mark.anyio
@pytest.mark.parametrize("active,role", [(True, False), (False, True), (False, False)])
async def test_no_existing_account_takeover(bootstrap, active, role):
    user = SimpleNamespace(is_active=active, is_superadmin=role)
    admin.user_repo.get_by_email.return_value = user
    with pytest.raises(SystemExit, match="SUPERADMIN_EMAIL"):
        await admin.bootstrap()
    assert (user.is_active, user.is_superadmin) == (active, role)
    admin.user_repo.create.assert_not_awaited()
    bootstrap.add.assert_not_called()


@pytest.mark.anyio
async def test_empty_configuration_skips_lookup(bootstrap, monkeypatch):
    monkeypatch.setenv("SUPERADMIN_EMAIL", "")
    monkeypatch.setenv("SUPERADMIN_PASSWORD", "")
    await admin.bootstrap()
    admin.user_repo.get_by_email.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize("field,value", [
    ("EMAIL", ""), ("PASSWORD", ""), ("PASSWORD", "short"), ("EMAIL", "bad-address"),
    ("DISPLAY_NAME", "x" * 65), ("PASSWORD", " " * 16), ("PASSWORD", "x" * 129),
])
async def test_invalid_config_fails_without_disclosing_inputs(bootstrap, monkeypatch, field, value):
    monkeypatch.setenv(f"SUPERADMIN_{field}", value)
    with pytest.raises(SystemExit, match="SUPERADMIN") as error:
        await admin.bootstrap()
    assert "test-only-initial-pw" not in str(error.value)
    admin.user_repo.get_by_email.assert_not_awaited()


def test_platform_timezone(monkeypatch):
    monkeypatch.delenv("APP_TIMEZONE", raising=False)
    config = dict(_env_file=None, secret_key="z" * 32, database_url="postgresql+asyncpg://db/test")
    assert Settings(**config).app_timezone == "UTC"
    monkeypatch.setenv("APP_TIMEZONE", "Asia/Shanghai")
    assert Settings(**config).app_timezone == "Asia/Shanghai"
    monkeypatch.setenv("APP_TIMEZONE", "Asic/Shanghai")
    with pytest.raises(ValidationError, match="APP_TIMEZONE"):
        Settings(**config)
