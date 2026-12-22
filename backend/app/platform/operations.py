"""Audited control of the current instance without assuming team membership."""
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DeployUnavailable, DeploymentNotFound, Forbidden, ValidationFailed
from app.core.principal import Principal
from app.modules.m01_users.service import audit_service
from app.modules.m02_projects.models.project import Project
from app.modules.m08_release.repo import deploy_repo, release_repo
from app.modules.m08_release.service import deploy_service


async def manage_instance(
    session: AsyncSession, actor: Principal, deployment_id: UUID,
    action: Literal["start", "stop", "restart", "delete"],
) -> None:
    if not actor.is_superadmin:
        raise Forbidden()
    item = await deploy_repo.get_deployment_any(session, deployment_id=deployment_id)
    if item is None:
        raise DeploymentNotFound()
    # Same lock order as cleanup. Re-read the current pointer before touching Docker.
    project = await session.scalar(select(Project.id).where(
        Project.id == item.project_id, Project.team_id == item.team_id, Project.deleted_at.is_(None),
    ).with_for_update())
    if project is None:
        raise DeploymentNotFound()
    target = await deploy_service.lock_instance(session, item)
    allowed = {"start": ("stopped",), "stop": ("deployed",), "restart": ("deployed",),
               "delete": ("stopped", "deployed")}
    if item.container_removed_at or item.status not in allowed.get(action, ()):
        raise ValidationFailed("当前实例状态不允许该操作，请刷新")
    if action in ("start", "restart"):
        live = await deploy_repo.live_deployments(session, project_id=project)
        if any(other.id != item.id for other in live):
            raise ValidationFailed("该项目另有运行中的版本")
    build = await release_repo.get_by_tag(session, team_id=item.team_id, tag=item.image_ref)
    if not build or build.project_id != project or build.removed_at or not build.image_id:
        raise ValidationFailed("无法核实当前实例的镜像归属")

    async def audit(status: int) -> None:
        path = f"/console/platform/apps/{deployment_id}"
        await audit_service.record(
            session, team_id=item.team_id, user_id=actor.user_id, user_email=actor.email,
            action=f"superadmin.instance.{action}", method="DELETE" if action == "delete" else "POST",
            path=path if action == "delete" else f"{path}/{action}", status_code=status, ip=None,
            detail={"project": str(project), "deployment": str(deployment_id), "port": target.host_port},
        )

    try:
        body = await deploy_service._builder_post("/maintenance/instance", {
            "action": action, "deployment": str(item.id), "name": item.container_name,
            "team": str(item.team_id), "project": str(project), "build": str(build.id),
            "image": build.image_id, "tag": item.image_ref,
        }, timeout=140)
        if body.get("ok") is not True:
            raise ValidationFailed("实例核验或操作失败，请刷新后重试")
    except (DeployUnavailable, ValidationFailed) as exc:
        await audit(exc.status_code)
        raise

    now = datetime.now(UTC)
    # A restart is not a new release; preserve its timestamp and list position.
    if action != "restart":
        item.finished_at = now
        item.status = "deployed" if action == "start" else "stopped"
    if action == "delete":
        item.container_removed_at = now
        target.last_deployment_id = target.last_deployed_at = None
    elif action == "start":
        target.last_deployed_at = now
    # record commits the state transition and the audit row together.
    await audit(204)
