"""Personal control is narrower than team operations, even for a platform admin."""
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.core.errors import (
    DeployActive, DeploymentNotFound, DeployUnavailable, Forbidden, TeamRoleInsufficient, ValidationFailed,
)
from app.core.principal import Membership, Principal
from app.modules.m01_users.service.audit_service import classify
from app.modules.m02_projects.repo import project_repo
from app.modules.m08_release.service import deploy_service as service
from app.modules.m09_runtime.service import runtime_service
from app.platform import console, operations

pytestmark = pytest.mark.anyio


@pytest.fixture
def app(monkeypatch):
    team = Membership(uuid4(), "Demo", "demo", "owner")
    principal = Principal(uuid4(), "owner@example.test", "Owner", "en", (team,), team.team_id)
    item = SimpleNamespace(
        id=uuid4(), team_id=team.team_id, created_by=principal.user_id, target_id=uuid4(),
        project_id=uuid4(), status="deployed", container_name="aif-app-demo-v2", revision=2,
        image_ref="demo:v2", port=8080, url="http://localhost:14100", error_code=None,
        rolled_back_from=None, log="", created_at=datetime.now(UTC), started_at=None, finished_at=None,
    )
    target = SimpleNamespace(id=item.target_id, last_deployment_id=item.id)
    monkeypatch.setattr(project_repo, "get", AsyncMock(return_value=object()))
    for method, result in {
        "get_deployment": item, "get_target_for_project": target, "active_deployment": None,
        "live_deployments": [], "update_deployment": None, "update_target": None,
    }.items():
        monkeypatch.setattr(service.repo, method, AsyncMock(return_value=result))
    builder = AsyncMock(return_value={"ok": True})
    monkeypatch.setattr(service, "_builder_post", builder)
    return SimpleNamespace(actor=principal, item=item, target=target, db=AsyncMock(), builder=builder)


async def test_team_owner_cannot_read_platform(app):
    with pytest.raises(Forbidden):
        await console.overview(app.db, app.actor, 7)
    app.db.execute.assert_not_awaited()


@pytest.mark.parametrize("action", ["start", "stop", "remove"])
async def test_even_superadmin_cannot_manage_another_publisher(app, action):
    actor = replace(app.actor, is_superadmin=True, user_id=uuid4())
    with pytest.raises(DeploymentNotFound):
        await service.manage_my_app(actor, app.db, app.item.id, action)
    app.builder.assert_not_awaited()


async def test_demotion_removes_control(app):
    member = replace(app.actor.memberships[0], role="member")
    with pytest.raises(TeamRoleInsufficient):
        await service.manage_my_app(replace(app.actor, memberships=(member,)), app.db, app.item.id, "stop")
    app.builder.assert_not_awaited()


async def test_stale_revision_and_concurrent_release_do_not_touch_builder(app):
    app.target.last_deployment_id = uuid4()
    with pytest.raises(DeploymentNotFound):
        await service.manage_my_app(app.actor, app.db, app.item.id, "remove")
    app.target.last_deployment_id = app.item.id
    service.repo.active_deployment.return_value = object()
    with pytest.raises(DeployActive):
        await service.manage_my_app(app.actor, app.db, app.item.id, "remove")
    app.builder.assert_not_awaited()
    app.db.commit.assert_not_awaited()


@pytest.mark.parametrize(("action", "before", "after"), [
    ("start", "stopped", "deployed"), ("stop", "deployed", "stopped"),
    ("remove", "deployed", "stopped"), ("remove", "stopped", "stopped"),
])
async def test_control_current_release(app, action, before, after):
    app.item.status = before
    await service.manage_my_app(app.actor, app.db, app.item.id, action)
    assert service.repo.get_target_for_project.await_args.kwargs["lock"]
    assert app.builder.await_args.args == (f"/containers/{action}", {"name": app.item.container_name})
    assert service.repo.update_deployment.await_args.kwargs["status"] == after
    if action == "remove":
        service.repo.update_target.assert_awaited_once_with(
            app.db, app.target.id, last_deployment_id=None, last_deployed_at=None,
        )
        assert classify("DELETE", f"/console/apps/{app.item.id}") == "deploy.delete"
    else:
        assert classify("POST", f"/console/apps/{app.item.id}/{action}") == f"deploy.{action}"
    app.db.commit.assert_awaited_once()


async def test_builder_failure_preserves_current_pointer(app):
    app.builder.return_value = {"ok": False}
    with pytest.raises(ValidationFailed):
        await service.manage_my_app(app.actor, app.db, app.item.id, "remove")
    service.repo.update_target.assert_not_awaited()
    service.repo.update_deployment.assert_not_awaited()
    app.db.commit.assert_not_awaited()


@pytest.fixture
def platform(app, monkeypatch):
    app.admin = replace(app.actor, is_superadmin=True, user_id=uuid4(), memberships=(), active_team_id=None)
    app.db.scalar.return_value = app.item.project_id
    app.item.container_removed_at = None
    app.target.host_port = 14100
    app.build = SimpleNamespace(id=uuid4(), project_id=app.item.project_id, image_id="sha256:" + "a" * 64,
                                removed_at=None)
    monkeypatch.setattr(service.repo, "get_deployment_any", AsyncMock(return_value=app.item))
    monkeypatch.setattr(operations.release_repo, "get_by_tag", AsyncMock(return_value=app.build))
    app.audit = AsyncMock()
    monkeypatch.setattr(operations.audit_service, "record", app.audit)
    return app


@pytest.mark.parametrize("action", ["start", "stop", "restart", "delete"])
async def test_team_owner_cannot_control_platform(platform, action):
    with pytest.raises(Forbidden):
        await operations.manage_instance(platform.db, platform.actor, platform.item.id, action)
    service.repo.get_deployment_any.assert_not_awaited()
    platform.builder.assert_not_awaited()


@pytest.mark.parametrize(("action", "before", "after"), [
    ("start", "stopped", "deployed"), ("stop", "deployed", "stopped"),
    ("restart", "deployed", "deployed"), ("delete", "deployed", "stopped"), ("delete", "stopped", "stopped"),
])
async def test_platform_controls_only_current_instance(platform, action, before, after):
    item, target = platform.item, platform.target
    item.status = before
    await operations.manage_instance(platform.db, platform.admin, item.id, action)
    assert service.repo.get_target_for_project.await_args.kwargs["lock"]
    path, data = platform.builder.await_args.args
    assert path == "/maintenance/instance" and data["action"] == action
    assert data["deployment"] == str(item.id) and data["build"] == str(platform.build.id)
    assert data["team"] == str(item.team_id) and data["project"] == str(item.project_id)
    assert item.status == after and target.host_port == 14100
    assert target.last_deployment_id == (None if action == "delete" else item.id)
    assert bool(item.container_removed_at) == (action == "delete")
    audit = platform.audit.await_args.kwargs
    assert audit["user_id"] == platform.admin.user_id and audit["team_id"] == item.team_id
    assert audit["status_code"] == 204 and audit["action"] == f"superadmin.instance.{action}"


async def test_platform_rejects_stale_or_unsafe_operation(platform):
    async def reject(action="delete", error=ValidationFailed):
        with pytest.raises(error):
            await operations.manage_instance(platform.db, platform.admin, platform.item.id, action)
    await reject("start")
    await reject("unknown")
    platform.target.last_deployment_id = uuid4()
    await reject(error=DeploymentNotFound)
    platform.target.last_deployment_id = platform.item.id
    service.repo.active_deployment.return_value = object()
    await reject(error=DeployActive)
    service.repo.active_deployment.return_value = None
    service.repo.live_deployments.return_value = [SimpleNamespace(id=uuid4())]
    await reject("restart")
    platform.build.project_id = uuid4()
    await reject()
    platform.db.scalar.return_value = None
    await reject(error=DeploymentNotFound)
    platform.builder.assert_not_awaited()


@pytest.mark.parametrize("error", [ValidationFailed, DeployUnavailable])
async def test_platform_logs_builder_failure_without_state_change(platform, error):
    if error is DeployUnavailable:
        platform.builder.side_effect = error()
    else:
        platform.builder.return_value = {"ok": False}
    with pytest.raises(error):
        await operations.manage_instance(platform.db, platform.admin, platform.item.id, "delete")
    assert platform.audit.await_args.kwargs["status_code"] == error.status_code
    assert platform.item.status == "deployed" and not platform.item.container_removed_at
    assert platform.target.last_deployment_id == platform.item.id


async def test_stale_sampler_cannot_undo_manual_stop(platform, monkeypatch):
    from unittest.mock import MagicMock

    from app.core import db

    session = platform.db
    factory = MagicMock()
    factory.return_value.__aenter__.return_value = session
    monkeypatch.setattr(db, "get_session_factory", lambda: factory)
    monkeypatch.setattr(runtime_service.runtime_repo, "all_live_deployments", AsyncMock(return_value=[platform.item]))
    monkeypatch.setattr(runtime_service.runtime_repo, "prune", AsyncMock())
    monkeypatch.setattr(runtime_service, "_inspect", AsyncMock(return_value={"status": "exited"}))
    monkeypatch.setattr(runtime_service, "_builder_post", platform.builder)
    # A stop completed between the sampler's initial DB query and target lock acquisition.
    session.refresh.side_effect = lambda item: setattr(item, "status", "stopped")
    await runtime_service._sample_all()
    session.refresh.assert_awaited_once_with(platform.item)
    platform.builder.assert_not_awaited()
