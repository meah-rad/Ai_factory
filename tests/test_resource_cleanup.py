"""Resource cleanup tests: no live Docker or external database required."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.core.errors import DeployImageMissing, DeployUnavailable, Forbidden, ValidationFailed
from app.modules.m08_release.schemas.deploy import DeploymentIn
from app.modules.m08_release.service import deploy_service as service
from app.platform import storage


@pytest.fixture
def builder(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "builder" / "server.py"
    spec = importlib.util.spec_from_file_location("qa_builder", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_docker", Mock())
    monkeypatch.setattr(module, "_traefik_remove", Mock())
    monkeypatch.setattr(module, "_traefik_toggle", Mock())
    return module


CID = "a" * 64
IMAGE = "sha256:" + "b" * 64
TAG = "aifactory/apps/demo:v2"
NAME = "aif-app-demo-v2"
OWNER = {k: str(uuid4()) for k in ("team", "project", "build")}
LABELS = " ".join(OWNER.values())
CONTAINER = f"{CID} /{NAME} {IMAGE} {TAG} exited 15 true {LABELS}"
PAYLOAD = dict(kind="container", tag=TAG, name=NAME, image=IMAGE, **OWNER)


@pytest.mark.parametrize("change", [
    {"exited": "running"}, {"exited": "paused"}, {"true": "false"},
    {OWNER["project"]: str(uuid4())}, {OWNER["build"]: str(uuid4())},
    {OWNER["team"]: str(uuid4())}, {IMAGE: "sha256:" + "c" * 64}, {TAG: TAG + "1"},
])
def test_no_removal_on_state_or_ownership_mismatch(builder, change):
    builder._docker.return_value = (0, CONTAINER.replace(*next(iter(change.items()))))
    assert builder._cleanup_resource(PAYLOAD) == "protected"
    assert builder._docker.call_count == 1
    builder._traefik_remove.assert_not_called()


def test_remove_verified_container_by_id_without_force(builder):
    builder._docker.side_effect = [(0, CONTAINER), (0, CID)]
    assert builder._cleanup_resource(PAYLOAD) == "removed"
    assert builder._docker.call_args.args[0] == ["docker", "container", "rm", CID]
    builder._traefik_remove.assert_called_once_with(NAME)


def test_image_reference_check_includes_stopped_containers(builder):
    image = (0, f"{IMAGE} 100 {LABELS}")
    builder._docker.side_effect = [image, (0, CID), image, (0, ""), (0, TAG)]
    request = dict(PAYLOAD, kind="image")
    assert builder._cleanup_resource(request) == "protected"
    assert builder._docker.call_args.args[0] == ["docker", "ps", "-aq", "--filter", "ancestor=" + IMAGE]
    assert builder._cleanup_resource(request) == "removed"
    assert builder._docker.call_args.args[0] == ["docker", "image", "rm", "--no-prune", TAG]


def test_missing_is_idempotent_but_errors_are_not_success(builder):
    builder._docker.side_effect = [(1, "Error: No such container: " + NAME), (1, "daemon down"),
                                   (0, CONTAINER), (1, "in use")]
    assert builder._cleanup_resource(PAYLOAD) == "absent"
    for _ in range(2):
        assert not builder._storage("/maintenance/cleanup", PAYLOAD)[1]["ok"]
    builder._traefik_remove.assert_not_called()


def test_batched_inventory_deduplicates_images_and_keeps_writable_size(builder):
    builder._docker.side_effect = [(0, IMAGE + "\n" + IMAGE), (0, CID),
                                   (0, f"{IMAGE} 100 {LABELS}"), (0, CONTAINER)]
    result = builder._inventory()
    assert len(result["images"]) == 1 and result["images"][0]["size"] == 100
    assert result["containers"][0]["size"] == 15
    assert builder._docker.call_args_list[2].args[0].count(IMAGE) == 1


def test_ports_include_stopped_and_dynamic_bindings(builder):
    builder._docker.side_effect = [(0, CID), (0, '[{"80/tcp":[{"HostPort":"14110"}]},'
                                              '{"81/tcp":[{"HostPort":"14111"}]}]')]
    assert builder._reserved_ports() == [14110, 14111]


@pytest.fixture
def plan():
    current = uuid4()
    def resource(kind):
        return storage.Resource(id=current if kind == "container" else uuid4(), kind=kind,
                                version=2, tag=TAG, size=12, protected=False, current=True)
    return storage.Preview(current_id=current, host_port=14100, latest_revision=2, can_release=True,
                           resources=[resource("container"), resource("image")])


def select_all(plan):
    return storage.Selection(current_id=plan.current_id, host_port=plan.host_port,
                             latest_revision=plan.latest_revision, release_port=True,
                             ids={r.id for r in plan.resources})


@pytest.mark.anyio
async def test_only_superadmin_before_any_database_or_builder_access(plan):
    actor, session = SimpleNamespace(is_superadmin=False), AsyncMock()
    with pytest.raises(Forbidden):
        await storage.preview(session, actor, uuid4())
    with pytest.raises(Forbidden):
        await storage.cleanup(session, actor, uuid4(), select_all(plan))
    session.scalar.assert_not_awaited()


def test_reject_foreign_stale_live_and_referenced_selections(plan):
    selection = select_all(plan)
    storage._validate(plan, selection)
    for change in ({"ids": {uuid4()}}, {"ids": {plan.resources[1].id}, "release_port": False},
                   {"latest_revision": 1}, {"current_id": None}, {"host_port": 14101}, {"ids": set()}):
        with pytest.raises(ValidationFailed):
            storage._validate(plan, selection.model_copy(update=change))
    plan.resources[0].protected = True
    with pytest.raises(ValidationFailed):
        storage._validate(plan, selection)


@pytest.mark.anyio
@pytest.mark.parametrize("outcome", ["protected", "absent", "removed"])
async def test_partial_cleanup_and_port_safety(plan, monkeypatch, outcome):
    actor = SimpleNamespace(user_id=uuid4(), email="demo@example.test")
    target = SimpleNamespace(last_deployment_id=plan.current_id, host_port=14100, image_ref=TAG)
    instance = SimpleNamespace(id=plan.current_id, container_name=NAME, log="old")
    image = SimpleNamespace(id=plan.resources[1].id, image_id=IMAGE, tag=TAG, build_log="old")
    monkeypatch.setattr(storage, "_load", AsyncMock(return_value=(
        plan, uuid4(), target, {TAG: image}, {plan.current_id: instance},
    )))
    mock = AsyncMock(return_value={"ok": True, "result": outcome})
    monkeypatch.setattr(service, "_builder_post", mock)
    monkeypatch.setattr(service, "docker_ports", AsyncMock(return_value={14100} if outcome == "absent" else set()))
    monkeypatch.setattr(storage.audit_service, "record", AsyncMock())
    result = await storage.cleanup(AsyncMock(), actor, uuid4(), select_all(plan))
    if outcome == "protected":
        assert mock.await_count == 1 and len(result.skipped) == 2
        assert target.last_deployment_id and instance.log and image.build_log
    else:
        assert target.last_deployment_id is None and not instance.log and not image.build_log
        assert [c.args[1]["kind"] for c in mock.await_args_list] == ["container", "image"]
    assert (target.host_port is None) == (outcome == "removed")
    assert storage.audit_service.record.await_args.kwargs["status_code"] == (200 if outcome == "removed" else 207)


@pytest.mark.anyio
async def test_removed_build_and_unavailable_builder(monkeypatch):
    build = SimpleNamespace(project_id=uuid4(), team_id=uuid4(), removed_at=True, status="succeeded", tag=TAG)
    monkeypatch.setattr(service.release_repo, "get_any", AsyncMock(return_value=build))
    with pytest.raises(DeployImageMissing):
        await service._resolve_image(AsyncMock(), build.project_id, build.team_id, DeploymentIn(build_id=uuid4()))
    monkeypatch.setattr(service, "_builder_post", AsyncMock(return_value={"ok": False}))
    assert await storage.disk_usage() is None
    with pytest.raises(DeployUnavailable):
        await service.docker_ports()


@pytest.mark.anyio
async def test_release_preview_protects_current_running_and_all_rollbacks(monkeypatch):
    project, team, build_id = uuid4(), uuid4(), uuid4()
    actor = SimpleNamespace(is_superadmin=True)
    image = SimpleNamespace(id=build_id, version=2, tag=TAG, image_id=IMAGE)
    items = [SimpleNamespace(id=uuid4(), revision=v, image_ref=TAG, status="stopped",
                             container_name=f"aif-app-demo-v{v}") for v in (3, 2)]
    target = SimpleNamespace(id=uuid4(), last_deployment_id=items[0].id, host_port=14100)
    db = AsyncMock()
    db.scalar.side_effect = [team, target]
    db.scalars.side_effect = [[image], items]
    monkeypatch.setattr(storage.release_repo, "active_build", AsyncMock(return_value=None))
    monkeypatch.setattr(storage.deploy_repo, "active_deployment", AsyncMock(return_value=None))
    monkeypatch.setattr(storage.deploy_repo, "latest_revision", AsyncMock(return_value=3))
    # Docker disagrees with the stopped status. Protect both the container and its shared image.
    actual = dict(team=str(team), project=str(project), build=str(build_id), tag=TAG, size=12,
                  name=items[0].container_name, state="running", image=IMAGE)
    monkeypatch.setattr(storage, "inventory", AsyncMock(return_value={"images": [actual], "containers": [actual]}))
    plan = await storage.preview(db, actor, project)
    assert not plan.can_release
    assert [r.protected for r in plan.resources] == [True, False, True]
    assert [r.current for r in plan.resources] == [True, False, True]


@pytest.mark.anyio
async def test_allocation_skips_db_and_docker_ports(monkeypatch):
    monkeypatch.setattr(service, "get_settings", lambda: SimpleNamespace(deploy_port_start=14100, deploy_port_end=14105))
    monkeypatch.setattr(service.repo, "used_ports", AsyncMock(return_value=[14100]))
    monkeypatch.setattr(service, "docker_ports", AsyncMock(return_value={14101, 14102}))
    assert await service._allocate_port(AsyncMock()) == 14103


def test_orphan_patrol_does_not_force_remove_running_container(builder, monkeypatch):
    monkeypatch.setattr(builder, "TRAEFIK_DYNAMIC_DIR", "")
    builder._docker.return_value = (0, f"{NAME}\trunning")
    status, result = builder._maintenance_orphans({"keep": [], "apply": True})
    assert status == 200 and not result["removed_containers"]
    assert builder._docker.call_count == 1


@pytest.mark.parametrize("action", ["start", "stop", "restart", "delete"])
def test_explicit_instance_operation_pins_verified_id(builder, action):
    instance = str(uuid4())
    row = CONTAINER if action == "start" else CONTAINER.replace("exited", "running") + " " + instance
    builder._docker.side_effect = [(0, row), (0, CID)]
    payload = dict(PAYLOAD, deployment=instance, action=action)
    assert builder._storage("/maintenance/instance", payload) == (200, {"ok": True})
    args = ["rm", "-f"] if action == "delete" else [action]
    assert builder._docker.call_args.args[0] == ["docker", *args, CID]
    if action == "delete":
        builder._traefik_remove.assert_called_once_with(NAME)
    else:
        builder._traefik_toggle.assert_called_once_with(NAME, action != "stop")


@pytest.mark.parametrize("change", [
    {"deployment": str(uuid4())}, {"image": None}, {"image": "sha256:" + "c" * 64},
    {"project": str(uuid4())}, {"name": NAME + "1"}, {"action": "invalid"}, {"action": "start"},
])
def test_instance_refuses_wrong_owner_state_or_action(builder, change):
    instance = str(uuid4())
    row = CONTAINER.replace("exited", "running") + " " + instance
    builder._docker.return_value = (0, row)
    payload = dict(PAYLOAD, deployment=instance, action="delete") | change
    assert not builder._storage("/maintenance/instance", payload)[1]["ok"]
    assert all(call.args[0][2] == "inspect" for call in builder._docker.call_args_list)
    builder._traefik_remove.assert_not_called()
    builder._traefik_toggle.assert_not_called()


def test_instance_docker_failure_does_not_change_routes(builder):
    builder._docker.side_effect = [(0, CONTAINER), (1, "failed")]
    payload = dict(PAYLOAD, deployment=str(uuid4()), action="start")
    assert not builder._storage("/maintenance/instance", payload)[1]["ok"]
    builder._traefik_toggle.assert_not_called()


@pytest.mark.parametrize("ip", ["", "127.0.0.1"])
def test_container_publish_binding_and_required_route(builder, tmp_path, ip):
    builder.HOST_BIND_IP = ip
    builder.TRAEFIK_DYNAMIC_DIR = str(tmp_path)
    builder._docker.return_value = (0, CID)
    name = service._container_name(f"long-project-1-{uuid4().hex}", 12)
    payload = dict(image=TAG, name=name, port=8080, host_port=14101, require_route=True,
                   labels={f"traefik.http.routers.{name}.rule": "Host(`app-123.example.net`)",
                           f"traefik.http.services.{name}.loadbalancer.server.port": "8080"})
    assert not builder._containers_run(dict(payload, labels={}))[1]["ok"]
    builder._docker.assert_not_called()
    assert builder._containers_run(payload)[1]["ok"]
    argv = builder._docker.call_args.args[0]
    assert argv[argv.index("-p") + 1] == ("127.0.0.1:14101:8080" if ip else "14101:8080")
    route = (tmp_path / f"{name}.yml").read_text()
    assert "app-123.example.net" in route and f"http://{name}:8080" in route
    builder._traefik_route = Mock(side_effect=OSError("disk full"))
    assert not builder._containers_run(payload)[1]["ok"]
    assert builder._containers_run(dict(payload, require_route=False))[1]["ok"]
