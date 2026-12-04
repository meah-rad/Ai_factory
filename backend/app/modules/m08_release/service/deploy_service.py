"""M08 应用部署服务（Day 16，ADR-032）。

边界：
* backend 不碰 docker.sock，所有容器操作都发到 builder；
* 一个项目一个部署目标（端口/域名稳定），每次上线追加一条 Deployment；
* 同一项目同时只允许一个 pending/deploying，避免两个容器抢同一个端口；
* 重新部署会停掉上一版仍在运行的容器（单实例），历史记录保留供 Day 18 回滚。
"""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import UTC, datetime

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import (
    DeployActive,
    DeploymentNotFound,
    DeployImageMissing,
    DeployTargetConflict,
    DeployTargetNotFound,
    DeployUnavailable,
    ProjectArchived,
    ProjectNotFound,
    TeamRequired,
    ValidationFailed,
)
from app.core.logging import get_logger
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m08_release.models.deploy import Deployment, DeployTarget
from app.modules.m08_release.repo import deploy_repo as repo
from app.modules.m08_release.repo import release_repo
from app.modules.m08_release.schemas.deploy import (
    DeployPlanOut,
    DeploymentIn,
    DeploymentOut,
    DeployTargetIn,
    DeployTargetOut,
)

logger = get_logger(__name__)

HOST_RE = re.compile(
    r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$"
)
SLUG_RE = re.compile(r"[^a-z0-9-]+")

_MAX_CONCURRENT_DEPLOYS = 2
_deploy_semaphore: asyncio.Semaphore | None = None
_project_locks: dict[uuid.UUID, asyncio.Lock] = {}


async def _load_project(session: AsyncSession, principal: Principal, project_id: uuid.UUID):
    if principal.active_team_id is None:
        raise TeamRequired()
    from app.modules.m02_projects.repo import project_repo

    project = await project_repo.get(
        session, project_id=project_id, team_id=principal.active_team_id
    )
    if project is None:
        raise ProjectNotFound()
    return project


def _slug(value: str) -> str:
    return SLUG_RE.sub("-", value.lower()).strip("-") or "app"


def _safe_host(value: str) -> str:
    host = value.strip().lower()
    if len(host) > 160 or not HOST_RE.match(host):
        raise ValidationFailed("域名格式不合法，例如 demo.apps.localhost")
    return host


def _target_out(target: DeployTarget) -> DeployTargetOut:
    return DeployTargetOut(
        id=target.id,
        team_id=target.team_id,
        project_id=target.project_id,
        kind=target.kind,
        app_host=target.app_host,
        port=target.port,
        image_ref=target.image_ref,
        env=dict(target.env or {}),
        enabled=target.enabled,
        last_deployment_id=target.last_deployment_id,
        last_deployed_at=target.last_deployed_at,
        created_at=target.created_at,
        updated_at=target.updated_at,
    )


def _deployment_out(item: Deployment) -> DeploymentOut:
    return DeploymentOut(
        id=item.id,
        team_id=item.team_id,
        project_id=item.project_id,
        target_id=item.target_id,
        revision=item.revision,
        image_ref=item.image_ref,
        container_name=item.container_name,
        port=item.port,
        url=item.url,
        status=item.status,
        error_code=item.error_code,
        log=item.log or "",
        created_at=item.created_at,
        started_at=item.started_at,
        finished_at=item.finished_at,
    )


def _allocate_port(used: list[int], start: int, end: int) -> int:
    taken = set(used)
    for port in range(start, end + 1):
        if port not in taken:
            return port
    raise DeployTargetConflict("部署端口段已用尽，请清理不再使用的部署目标")


async def get_target(
    principal: Principal, session: AsyncSession, project_id: uuid.UUID
) -> DeployTargetOut | None:
    require_permission(principal, "project:read")
    project = await _load_project(session, principal, project_id)
    target = await repo.get_target_for_project(
        session, project_id=project.id, team_id=project.team_id
    )
    return _target_out(target) if target is not None else None


async def upsert_target(
    principal: Principal,
    session: AsyncSession,
    project_id: uuid.UUID,
    payload: DeployTargetIn,
) -> DeployTargetOut:
    settings = get_settings()
    require_permission(principal, "project:write")
    project = await _load_project(session, principal, project_id)
    if project.status == "archived":
        raise ProjectArchived()

    default_host = f"{_slug(project.slug)}.{settings.deploy_base_domain}".lower()
    app_host = _safe_host(payload.app_host or default_host)
    if await repo.host_taken(
        session, app_host=app_host, exclude_project_id=project.id
    ):
        raise DeployTargetConflict("该域名已被其他项目占用")

    target = await repo.get_target_for_project(
        session, project_id=project.id, team_id=project.team_id
    )
    if target is None:
        port = _allocate_port(
            await repo.used_ports(session), settings.deploy_port_start, settings.deploy_port_end
        )
        target = await repo.create_target(
            session,
            team_id=project.team_id,
            project_id=project.id,
            kind=payload.kind,
            app_host=app_host,
            port=port,
            image_ref=payload.image_ref,
            env=payload.env,
            enabled=payload.enabled,
            created_by=principal.user_id,
        )
    else:
        await repo.update_target(
            session,
            target.id,
            kind=payload.kind,
            app_host=app_host,
            image_ref=payload.image_ref,
            env=dict(payload.env),
            enabled=payload.enabled,
            updated_at=datetime.now(UTC),
        )
    await session.commit()
    await session.refresh(target)
    return _target_out(target)


async def plan(
    principal: Principal, session: AsyncSession, project_id: uuid.UUID
) -> DeployPlanOut:
    require_permission(principal, "project:read")
    settings = get_settings()
    project = await _load_project(session, principal, project_id)
    target = await repo.get_target_for_project(
        session, project_id=project.id, team_id=project.team_id
    )
    images = await release_repo.list_for_project(
        session, team_id=project.team_id, project_id=project.id, limit=50
    )
    return DeployPlanOut(
        target=_target_out(target) if target is not None else None,
        images=[item.tag for item in images if item.status == "succeeded"],
        ports_used=await repo.used_ports(session),
        base_domain=settings.deploy_base_domain,
    )


async def deploy(
    principal: Principal,
    session: AsyncSession,
    project_id: uuid.UUID,
    payload: DeploymentIn,
) -> DeploymentOut:
    require_permission(principal, "project:write")
    project = await _load_project(session, principal, project_id)
    if project.status == "archived":
        raise ProjectArchived()

    target = await repo.get_target_for_project(
        session, project_id=project.id, team_id=project.team_id
    )
    if target is None:
        raise DeployTargetNotFound()

    image_ref = await _resolve_image(session, project.id, project.team_id, payload)
    if await repo.active_deployment(session, project_id=project.id) is not None:
        raise DeployActive()

    revision = await repo.latest_revision(session, target_id=target.id) + 1
    container_name = f"aif-app-{_slug(project.slug)[:48]}-v{revision}"
    item = await repo.create_deployment(
        session,
        target_id=target.id,
        project_id=project.id,
        team_id=project.team_id,
        revision=revision,
        image_ref=image_ref,
        container_name=container_name,
        port=target.port,
        created_by=principal.user_id,
    )
    await session.commit()
    await session.refresh(item)
    logger.info(
        "deploy_queued",
        extra={"deployment_id": str(item.id), "image": image_ref, "port": target.port},
    )
    _schedule(item.id)
    return _deployment_out(item)


async def _resolve_image(
    session: AsyncSession, project_id: uuid.UUID, team_id: uuid.UUID, payload: DeploymentIn
) -> str:
    if payload.build_id is not None:
        build = await release_repo.get_any(session, image_id=payload.build_id)
        if (
            build is None
            or build.project_id != project_id
            or build.status != "succeeded"
            or not build.tag
        ):
            raise DeployImageMissing()
        return build.tag
    if payload.image_ref:
        # 只允许部署本项目构建成功过的镜像，避免把任意镜像拉进内网。
        builds = await release_repo.list_for_project(
            session, team_id=team_id, project_id=project_id, limit=200
        )
        matched = next(
            (
                item
                for item in builds
                if item.status == "succeeded" and item.tag == payload.image_ref.strip()
            ),
            None,
        )
        if matched is None:
            raise DeployImageMissing()
        return matched.tag
    raise DeployImageMissing("请选择一次成功的构建，或填写镜像引用")


def _schedule(deployment_id: uuid.UUID) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning("deploy_schedule_no_loop", extra={"deployment_id": str(deployment_id)})
        return
    loop.create_task(_run_deploy_safe(deployment_id))


def _semaphore() -> asyncio.Semaphore:
    global _deploy_semaphore
    if _deploy_semaphore is None:
        _deploy_semaphore = asyncio.Semaphore(_MAX_CONCURRENT_DEPLOYS)
    return _deploy_semaphore


def _lock_for(project_id: uuid.UUID) -> asyncio.Lock:
    lock = _project_locks.get(project_id)
    if lock is None:
        lock = asyncio.Lock()
        _project_locks[project_id] = lock
    return lock


async def _run_deploy_safe(deployment_id: uuid.UUID) -> None:
    try:
        await _run_deploy(deployment_id)
    except Exception as exc:  # noqa: BLE001 - 后台任务必须收敛状态
        logger.exception("deploy_crashed", extra={"deployment_id": str(deployment_id)})
        try:
            from app.core.db import get_session_factory

            factory = get_session_factory()
            async with factory() as session:
                await repo.update_deployment(
                    session,
                    deployment_id,
                    status="failed",
                    error_code="DEPLOY_CRASHED",
                    log=f"部署器内部错误：{exc}",
                    finished_at=datetime.now(UTC),
                )
                await session.commit()
        except Exception:  # noqa: BLE001
            logger.exception("deploy_crash_record_failed")


async def _update(deployment_id: uuid.UUID, **fields: object) -> None:
    from app.core.db import get_session_factory

    factory = get_session_factory()
    async with factory() as session:
        await repo.update_deployment(session, deployment_id, **fields)
        await session.commit()


async def _run_deploy(deployment_id: uuid.UUID) -> None:
    from app.core.db import get_session_factory

    factory = get_session_factory()
    async with factory() as session:
        item = await repo.get_deployment_any(session, deployment_id=deployment_id)
        if item is None:
            return
        target = await repo.get_target_any(session, target_id=item.target_id)
        if target is None:
            await repo.update_deployment(
                session,
                deployment_id,
                status="failed",
                error_code="DEPLOY_TARGET_NOT_FOUND",
                finished_at=datetime.now(UTC),
            )
            await session.commit()
            return
        project_id = item.project_id
        container_name = item.container_name
        image_ref = item.image_ref
        port = item.port
        env = dict(target.env or {})
        app_host = target.app_host
        target_id = target.id

    async with _semaphore(), _lock_for(project_id):
        await _update(deployment_id, status="deploying", started_at=datetime.now(UTC))

        # 单实例：先停掉该项目仍在运行的旧容器，避免同端口冲突与流量分裂。
        async with factory() as session:
            for old in await repo.live_deployments(session, project_id=project_id):
                if old.id == deployment_id:
                    continue
                try:
                    await _builder_post("/containers/stop", {"name": old.container_name})
                except DeployUnavailable:
                    raise
                except Exception:  # noqa: BLE001 - 旧容器可能已经不在了
                    logger.warning("deploy_stop_old_failed", extra={"name": old.container_name})
                await repo.update_deployment(
                    session, old.id, status="stopped", finished_at=datetime.now(UTC)
                )
            await session.commit()

        labels = {
            "traefik.enable": "true",
            f"traefik.http.routers.{container_name}.rule": f"Host(`{app_host}`)",
            f"traefik.http.routers.{container_name}.entrypoints": "web",
            f"traefik.http.services.{container_name}.loadbalancer.server.port": "8080",
            "aifactory.managed": "true",
        }
        payload = {
            "image": image_ref,
            "name": container_name,
            "port": port,
            "env": env,
            "labels": labels,
        }
        try:
            body = await _builder_post(
                "/containers/run", payload, timeout=get_settings().deploy_request_timeout_seconds
            )
        except DeployUnavailable as exc:
            await _update(
                deployment_id,
                status="failed",
                error_code="DEPLOY_UNAVAILABLE",
                log=str(exc.message),
                finished_at=datetime.now(UTC),
            )
            raise
        if not body.get("ok"):
            await _update(
                deployment_id,
                status="failed",
                error_code="DEPLOY_CONTAINER_FAILED",
                log=str(body.get("log") or body.get("error") or "docker run 失败")[:200_000],
                finished_at=datetime.now(UTC),
            )
            return

        url = f"http://{app_host}"
        log = str(body.get("log") or "")[:200_000]
        await _update(
            deployment_id,
            status="deployed",
            url=url,
            log=log,
            finished_at=datetime.now(UTC),
        )
        async with factory() as session:
            await repo.update_target(
                session,
                target_id,
                last_deployment_id=deployment_id,
                last_deployed_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
            await session.commit()
        logger.info(
            "deploy_succeeded",
            extra={"deployment_id": str(deployment_id), "url": url, "port": port},
        )


async def _builder_post(
    path: str, payload: dict, *, timeout: float | None = None
) -> dict:
    settings = get_settings()
    url = f"{settings.builder_url.rstrip('/')}{path}"
    try:
        async with httpx.AsyncClient(timeout=timeout or 60.0) as client:
            response = await client.post(
                url, json=payload, headers={"X-Builder-Token": settings.builder_token}
            )
    except httpx.HTTPError as exc:
        logger.warning("builder_unavailable", extra={"path": path, "error": str(exc)})
        raise DeployUnavailable() from exc
    try:
        return response.json() if response.content else {}
    except ValueError:
        return {"ok": False, "error": "builder 返回了非 JSON 响应"}


async def stop_deployment(
    principal: Principal, session: AsyncSession, deployment_id: uuid.UUID
) -> DeploymentOut:
    require_permission(principal, "project:write")
    item = await _get_owned(session, principal, deployment_id)
    if item.status not in ("deployed", "stopped"):
        raise ValidationFailed("只有已部署或已停止的部署可以启停")
    if item.status == "deployed":
        try:
            body = await _builder_post("/containers/stop", {"name": item.container_name})
        except DeployUnavailable:
            raise
        await repo.update_deployment(
            session,
            item.id,
            status="stopped",
            log=str(body.get("log") or item.log or "")[:200_000],
            finished_at=datetime.now(UTC),
        )
        await session.commit()
        await session.refresh(item)
    return _deployment_out(item)


async def start_deployment(
    principal: Principal, session: AsyncSession, deployment_id: uuid.UUID
) -> DeploymentOut:
    require_permission(principal, "project:write")
    item = await _get_owned(session, principal, deployment_id)
    if item.status != "stopped":
        raise ValidationFailed("只有已停止的部署可以重新启动")
    try:
        body = await _builder_post("/containers/start", {"name": item.container_name})
    except DeployUnavailable:
        raise
    await repo.update_deployment(
        session,
        item.id,
        status="deployed",
        log=str(body.get("log") or item.log or "")[:200_000],
        finished_at=datetime.now(UTC),
    )
    await session.commit()
    await session.refresh(item)
    return _deployment_out(item)


async def _get_owned(
    session: AsyncSession, principal: Principal, deployment_id: uuid.UUID
) -> Deployment:
    if principal.active_team_id is None:
        raise TeamRequired()
    item = await repo.get_deployment(
        session, deployment_id=deployment_id, team_id=principal.active_team_id
    )
    if item is None:
        raise DeploymentNotFound()
    return item


async def list_deployments(
    principal: Principal,
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    limit: int = 20,
) -> list[DeploymentOut]:
    require_permission(principal, "project:read")
    project = await _load_project(session, principal, project_id)
    items = await repo.list_for_project(
        session, team_id=project.team_id, project_id=project.id, limit=min(max(limit, 1), 100)
    )
    return [_deployment_out(item) for item in items]


async def get_deployment(
    principal: Principal, session: AsyncSession, deployment_id: uuid.UUID
) -> DeploymentOut:
    require_permission(principal, "project:read")
    item = await _get_owned(session, principal, deployment_id)
    return _deployment_out(item)
