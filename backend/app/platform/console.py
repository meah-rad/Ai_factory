"""Read models for the hosted-app console. Never load logs, env, code or credentials."""
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import and_, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import Forbidden
from app.core.principal import Principal
from app.core.rbac import can
from app.modules.m01_users.models.team import Team, TeamMember
from app.modules.m01_users.models.user import User
from app.modules.m01_users.service import audit_service
from app.modules.m02_projects.models.project import Project, ProjectMember
from app.modules.m08_release.models.deploy import Deployment, DeployTarget
from app.modules.m09_runtime.models.runtime import ContainerStat
from app.modules.m11_analytics.models.analytics import VisitEvent
from app.platform.storage import Disk, disk_usage


class AppRow(BaseModel):
    disk: Disk | None = None
    project_id: UUID
    name: str
    project_status: str
    team_id: UUID
    team: str
    deployment_id: UUID | None
    revision: int | None
    status: str
    url: str | None
    host_port: int | None
    deployed_at: datetime | None
    pv: int
    uv: int
    errors: int
    cpu_pct: float | None
    mem_mb: float | None
    net_rx_mb: float | None
    net_tx_mb: float | None
    sampled_at: datetime | None


class PlatformProject(AppRow):
    creator_id: UUID | None
    deployer_id: UUID | None
    latest_status: str | None
    latest_deployer_id: UUID | None


class TeamRow(BaseModel):
    id: UUID
    name: str
    slug: str
    is_active: bool


class UserRow(BaseModel):
    id: UUID
    display_name: str
    email: str
    is_active: bool
    is_superadmin: bool


class TeamRole(BaseModel):
    team_id: UUID
    user_id: UUID
    role: str


class ProjectRole(BaseModel):
    project_id: UUID
    user_id: UUID
    role: str


class PlatformOverview(BaseModel):
    teams: list[TeamRow]
    users: list[UserRow]
    memberships: list[TeamRole]
    collaborators: list[ProjectRole]
    projects: list[PlatformProject]


def _projects(days: int, *, personal: Principal | None):
    # Indexed lateral lookups keep each project to one row, even with many samples/versions.
    start = datetime.now(UTC) - timedelta(days=days)
    traffic = (
        select(
            func.count().label("pv"),
            func.count(func.distinct(VisitEvent.ip_hash)).label("uv"),
            func.count().filter(VisitEvent.status >= 500).label("errors"),
        )
        .where(VisitEvent.project_id == Project.id, VisitEvent.team_id == Project.team_id,
               VisitEvent.ts >= start)
        .correlate(Project).lateral()
    )
    stat = (
        select(ContainerStat.cpu_pct, ContainerStat.mem_mb, ContainerStat.net_rx_mb,
               ContainerStat.net_tx_mb, ContainerStat.sampled_at)
        .where(ContainerStat.deployment_id == Deployment.id)
        .order_by(ContainerStat.sampled_at.desc()).limit(1).correlate(Deployment).lateral()
    )
    query = (
        select(
            Project.id.label("project_id"), Project.name, Project.status.label("project_status"),
            Team.id.label("team_id"), Team.name.label("team"),
            Deployment.id.label("deployment_id"), Deployment.revision,
            func.coalesce(Deployment.status, "unpublished").label("status"), Deployment.url,
            DeployTarget.host_port, DeployTarget.last_deployed_at.label("deployed_at"),
            traffic, stat,
        )
        .select_from(Project)
        .join(Team, Team.id == Project.team_id)
        .outerjoin(DeployTarget, and_(DeployTarget.project_id == Project.id,
                                     DeployTarget.team_id == Team.id))
        .outerjoin(Deployment, and_(Deployment.id == DeployTarget.last_deployment_id,
                                   Deployment.target_id == DeployTarget.id,
                                   Deployment.project_id == Project.id, Deployment.team_id == Team.id))
        .outerjoin(traffic, true()).outerjoin(stat, true())
        .where(Project.deleted_at.is_(None))
        .order_by(DeployTarget.last_deployed_at.desc().nulls_last(), Project.created_at.desc())
    )
    if personal is not None:
        # 团队 owner/admin 可以查看和管理团队内全部项目；普通成员保留原有的个人部署视图。
        managed_teams = [m.team_id for m in personal.memberships if can(m.role, "deploy:execute")]
        if managed_teams:
            return query.where(Team.id.in_(managed_teams))
        return query.where(Team.id.in_([m.team_id for m in personal.memberships]),
                           Deployment.created_by == personal.user_id,
                           Deployment.status.in_(("deployed", "stopped")))

    # A failed update must not hide a still-running previous release.
    attempt = aliased(Deployment)
    latest = (
        select(attempt.status.label("latest_status"), attempt.created_by.label("latest_deployer_id"))
        .where(attempt.target_id == DeployTarget.id)
        .order_by(attempt.revision.desc()).limit(1).correlate(DeployTarget).lateral()
    )
    return query.outerjoin(latest, true()).add_columns(
        Project.created_by.label("creator_id"), Deployment.created_by.label("deployer_id"), latest,
    )


async def _add_disk(rows: list[AppRow]) -> None:
    if rows and (usage := await disk_usage()) is not None:
        for row in rows:
            row.disk = usage[str(row.team_id), str(row.project_id)]


async def my_apps(session: AsyncSession, principal: Principal, days: int) -> list[AppRow]:
    rows = await session.execute(_projects(days, personal=principal))
    apps = [AppRow.model_validate(row) for row in rows.mappings()]
    await _add_disk(apps)
    return apps


async def overview(session: AsyncSession, principal: Principal, days: int) -> PlatformOverview:
    if not principal.is_superadmin:
        raise Forbidden()
    projects = await session.execute(_projects(days, personal=None))
    users = await session.execute(select(
        User.id, User.display_name, User.email, User.is_active, User.is_superadmin,
    ).order_by(User.display_name))
    teams = await session.execute(select(Team.id, Team.name, Team.slug, Team.is_active)
                                  .order_by(Team.name))
    memberships = await session.execute(select(TeamMember.team_id, TeamMember.user_id, TeamMember.role))
    collaborators = await session.execute(
        select(ProjectMember.project_id, ProjectMember.user_id, ProjectMember.role)
        .join(Project, Project.id == ProjectMember.project_id).where(Project.deleted_at.is_(None))
    )
    result = PlatformOverview(
        projects=projects.mappings().all(), users=users.mappings().all(),
        teams=teams.mappings().all(), memberships=memberships.mappings().all(),
        collaborators=collaborators.mappings().all(),
    )
    await _add_disk(result.projects)
    await audit_service.record(
        session, team_id=None, user_id=principal.user_id, user_email=principal.email,
        action="superadmin.overview", method="GET", path="/console/platform",
        status_code=200, ip=None, detail={"days": days},
    )
    return result
