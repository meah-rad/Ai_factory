"""Project-scoped Docker accounting and explicit, audited platform maintenance."""
from collections import defaultdict
from datetime import UTC, datetime
from time import monotonic
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.core.errors import (
    BuildActive, DeployActive, DeployUnavailable, Forbidden, ProjectNotFound, ValidationFailed,
)
from app.core.principal import Principal
from app.modules.m01_users.service import audit_service
from app.modules.m02_projects.models.project import Project
from app.modules.m08_release.models.deploy import Deployment, DeployTarget
from app.modules.m08_release.models.image import BuildImage
from app.modules.m08_release.repo import deploy_repo, release_repo
from app.modules.m08_release.service import deploy_service


class Disk(BaseModel):
    image_bytes: int = 0
    writable_bytes: int = 0


async def inventory() -> dict:
    body = await deploy_service._builder_post("/maintenance/storage", {}, timeout=12)
    if not body.get("ok") or not all(isinstance(body.get(k), list) for k in ("images", "containers")):
        raise DeployUnavailable()
    return body


async def disk_usage() -> dict[tuple[str, str], Disk] | None:
    # One batched snapshot for the entire list. Missing metrics must not look like zero use.
    try:
        body = await inventory()
    except DeployUnavailable:
        return None
    totals = defaultdict(Disk)
    for row in body["images"]:
        totals[row["team"], row["project"]].image_bytes += row["size"]
    for row in body["containers"]:
        totals[row["team"], row["project"]].writable_bytes += row["size"]
    return totals


class Resource(BaseModel):
    id: UUID
    kind: Literal["container", "image"]
    version: int
    tag: str
    size: int | None
    current: bool
    protected: bool


class Snapshot(BaseModel):
    current_id: UUID | None
    host_port: int | None
    latest_revision: int


class Preview(Snapshot):
    resources: list[Resource]
    can_release: bool


class Selection(Snapshot):
    model_config = ConfigDict(extra="forbid")
    ids: set[UUID] = Field(max_length=50)
    release_port: bool = False


class CleanupResult(BaseModel):
    removed: list[UUID] = Field(default_factory=list)
    absent: list[UUID] = Field(default_factory=list)
    skipped: list[UUID] = Field(default_factory=list)
    released_port: int | None = None


async def _load(
    session: AsyncSession, actor: Principal, project_id: UUID, *, lock: bool,
) -> tuple[Preview, UUID, DeployTarget | None, dict[str, BuildImage], dict[UUID, Deployment]]:
    if not actor.is_superadmin:
        raise Forbidden()
    query = select(Project.team_id).where(Project.id == project_id, Project.deleted_at.is_(None))
    team = await session.scalar(query.with_for_update() if lock else query)
    if team is None:
        raise ProjectNotFound()
    target_query = select(DeployTarget).options(load_only(
        DeployTarget.id, DeployTarget.host_port, DeployTarget.last_deployment_id, DeployTarget.image_ref,
    )).where(DeployTarget.project_id == project_id, DeployTarget.team_id == team)
    target = await session.scalar(target_query.with_for_update() if lock else target_query)
    if await release_repo.active_build(session, project_id=project_id):
        raise BuildActive()
    if await deploy_repo.active_deployment(session, project_id=project_id):
        raise DeployActive()
    builds = await session.scalars(select(BuildImage).options(load_only(
        BuildImage.id, BuildImage.tag, BuildImage.version, BuildImage.image_id,
    )).where(BuildImage.project_id == project_id, BuildImage.team_id == team,
             BuildImage.removed_at.is_(None)).order_by(BuildImage.version.desc()))
    images = {b.tag: b for b in builds}
    instances = list(await session.scalars(select(Deployment).options(load_only(
        Deployment.id, Deployment.status, Deployment.container_name, Deployment.image_ref,
        Deployment.revision,
    )).where(Deployment.project_id == project_id, Deployment.team_id == team,
             Deployment.container_removed_at.is_(None)).order_by(Deployment.revision.desc())))
    body = await inventory()
    live = {c["name"]: c for c in body["containers"]}
    by_build = {i["build"]: i for i in body["images"]
                if i["project"] == str(project_id) and i["team"] == str(team)}
    current = target.last_deployment_id if target else None
    port = target.host_port if target else None
    resources = []
    # Unknown managed instances cannot be deleted or have their port freed by this request.
    known_names = {i.container_name for i in instances}
    unknown = any(c["project"] == str(project_id) and c["name"] not in known_names
                  for c in body["containers"])
    blocked = set()
    current_tag = None
    for item in instances:
        ref = item.image_ref
        actual = live.get(item.container_name)
        protected = item.status not in ("stopped", "failed") or ref not in images or bool(actual and (
            actual["state"] not in ("exited", "created", "dead")
            or actual["build"] != str(images[ref].id) or actual["tag"] != ref
            or actual["project"] != str(project_id) or actual["team"] != str(team)
        ))
        if protected:
            blocked.add(ref)
        if current == item.id:
            current_tag = ref
        resources.append(Resource(id=item.id, kind="container", version=item.revision, tag=ref,
                                  size=actual["size"] if actual else None, current=current == item.id,
                                  protected=protected))
    if current and not current_tag:
        raise ValidationFailed("当前部署记录不完整，请先核查")
    for tag, build in images.items():
        actual = by_build.get(str(build.id))
        mismatch = bool(actual and build.image_id and actual["image"] != build.image_id)
        resources.append(Resource(id=build.id, kind="image", version=build.version, tag=tag,
                                  size=actual["size"] if actual else None, current=tag == current_tag,
                                  protected=tag in blocked or mismatch))
    revision = await deploy_repo.latest_revision(session, target_id=target.id) if target else 0
    preview = Preview(current_id=current, host_port=port, latest_revision=revision,
                      resources=resources, can_release=bool(port and not blocked and not unknown))
    return preview, team, target, images, {d.id: d for d in instances}


async def preview(session: AsyncSession, actor: Principal, project_id: UUID) -> Preview:
    plan, *_ = await _load(session, actor, project_id, lock=False)
    return plan


def _validate(plan: Preview, selection: Selection) -> None:
    remaining = [r for r in plan.resources if r.kind == "container" and r.id not in selection.ids]
    if (selection.current_id, selection.host_port, selection.latest_revision) != (
        plan.current_id, plan.host_port, plan.latest_revision,
    ):
        raise ValidationFailed("部署或端口已变化，请重新预览")
    if not selection.ids and not selection.release_port:
        raise ValidationFailed("请选择要清理的资源")
    if not selection.ids <= {r.id for r in plan.resources if not r.protected}:
        raise ValidationFailed("不能清理受保护或不属于该项目的资源")
    kept = {r.tag for r in remaining}
    if any(r.kind == "image" and r.id in selection.ids and r.tag in kept for r in plan.resources):
        raise ValidationFailed("请先移除关联实例")
    if selection.release_port and (
        not plan.can_release or any(r.current or r.size is not None for r in remaining)
    ):
        raise ValidationFailed("仍有保留实例，不能释放端口")


async def cleanup(session: AsyncSession, actor: Principal, project_id: UUID,
                  selection: Selection) -> CleanupResult:
    plan, team, target, images, instances = await _load(session, actor, project_id, lock=True)
    _validate(plan, selection)
    result = CleanupResult()
    failed_tags = set()
    now = datetime.now(UTC)
    # Bound the time holding both locks, including when Docker becomes unresponsive.
    deadline = monotonic() + 85
    # Containers precede images. Never infer success from an unavailable Builder.
    for resource in plan.resources:
        if resource.id not in selection.ids:
            continue
        build = images[resource.tag]
        item = instances.get(resource.id)
        payload = dict(kind=resource.kind, project=str(project_id), team=str(team),
                       build=str(build.id), image=build.image_id, tag=build.tag,
                       name=item.container_name if item else None)
        outcome = None
        if resource.tag not in failed_tags and monotonic() < deadline:
            try:
                body = await deploy_service._builder_post("/maintenance/cleanup", payload, timeout=50)
                outcome = body.get("result") if body.get("ok") else None
            except DeployUnavailable:
                deadline = 0  # Do not repeatedly time out on the remaining batch.
        if outcome not in ("removed", "absent"):
            result.skipped.append(resource.id)
            failed_tags.add(resource.tag)
            continue
        (result.removed if outcome == "removed" else result.absent).append(resource.id)
        if item:
            item.container_removed_at = now
            item.log = ""
            if target and target.last_deployment_id == item.id:
                target.last_deployment_id = target.last_deployed_at = None
        else:
            build.removed_at = now
            build.build_log = ""
            if target and target.image_ref == build.tag:
                target.image_ref = None
    if selection.release_port and not result.skipped and target and not target.last_deployment_id:
        try:
            if target.host_port not in await deploy_service.docker_ports():
                result.released_port = target.host_port
                target.host_port = None
        except DeployUnavailable:
            pass
    partial = bool(result.skipped or (selection.release_port and not result.released_port))
    # record() commits resource markers and the audit entry in the same transaction.
    await audit_service.record(
        session, team_id=team, user_id=actor.user_id, user_email=actor.email,
        action="superadmin.cleanup", method="POST", path=f"/console/platform/projects/{project_id}/cleanup",
        status_code=207 if partial else 200, ip=None,
        detail={"project": str(project_id), "release_requested": selection.release_port,
                **result.model_dump(mode="json")},
    )
    return result
