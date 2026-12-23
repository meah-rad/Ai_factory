"""M08 应用部署服务（Day 16，ADR-032）。

边界：
* backend 不碰 docker.sock，所有容器操作都发到 builder；
* 一个项目一个部署目标（域名稳定），应用经 Traefik 在 Docker 内部网络访问；
* 同一项目同时只允许一个 pending/deploying，避免并发替换同一应用；
* 重新部署会停掉上一版仍在运行的容器（单实例），历史记录保留供 Day 18 回滚。
"""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import UTC, datetime
from typing import Literal

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import DNS_HOST_RE, get_settings
from app.core.errors import (
    ContainerNotFound,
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
from app.modules.m02_projects.service import project_access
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

SLUG_RE = re.compile(r"[^a-z0-9-]+")
# 可以回滚到的历史状态。failed 只是候选：还要求镜像仍在本机。
ROLLBACKABLE_STATUSES = ("deployed", "stopped", "failed")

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


def _container_name(slug: str, revision: int) -> str:
    return f"aif-app-{_slug(slug)[:48]}-v{revision}"


def rollback_allowed(status: str, *, is_current: bool) -> bool:
    """回滚策略（Day 18）：历史版本可回滚，当前运行版本不需要回滚。"""
    return status in ROLLBACKABLE_STATUSES and not (status == "deployed" and is_current)


def _safe_host(value: str) -> str:
    host = value.strip().lower()
    if len(host) > 160 or not DNS_HOST_RE.fullmatch(host):
        raise ValidationFailed("域名格式不合法，例如 demo.apps.localhost")
    return host


def _https_host(project_id: uuid.UUID, requested: str | None) -> str:
    # One stable, single-level DNS label. Tenants cannot claim another app or the console.
    host = f"app-{project_id.hex}.{get_settings().deploy_base_domain}"
    if requested is not None and _safe_host(requested) != host:
        raise ValidationFailed(
            "HTTPS 模式由平台分配域名。请省略 app_host 重新保存部署目标，或用发布 Skill 的 --auto-host 迁移。"
        )
    return host


def _deployment_url(project_id: uuid.UUID, host: str, port: int | None) -> str:
    settings = get_settings()
    if settings.deploy_url_mode == "https":
        return f"https://{_https_host(project_id, host)}"
    return f"http://{settings.deploy_public_host}:{port}"


def _target_out(target: DeployTarget) -> DeployTargetOut:
    return DeployTargetOut(
        id=target.id,
        team_id=target.team_id,
        project_id=target.project_id,
        kind=target.kind,
        app_host=target.app_host,
        host_port=target.host_port,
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
        container_removed_at=getattr(item, "container_removed_at", None),
        revision=item.revision,
        image_ref=item.image_ref,
        container_name=item.container_name,
        port=item.port,
        url=item.url,
        status=item.status,
        error_code=item.error_code,
        rolled_back_from=item.rolled_back_from,
        log=item.log or "",
        created_at=item.created_at,
        started_at=item.started_at,
        finished_at=item.finished_at,
    )


async def get_target(
    principal: Principal, session: AsyncSession, project_id: uuid.UUID
) -> DeployTargetOut | None:
    require_permission(principal, "project:read")
    project = await _load_project(session, principal, project_id)
    target = await repo.get_target_for_project(
        session, project_id=project.id, team_id=project.team_id
    )
    return _target_out(target) if target is not None else None


async def docker_ports() -> set[int]:
    result = await _builder_post("/maintenance/ports", {}, timeout=20)
    ports = result.get("ports")
    if not result.get("ok") or not isinstance(ports, list) or not all(type(p) is int for p in ports):
        raise DeployUnavailable("无法核验 Docker 端口，请检查 Builder 版本")
    return set(ports)


async def _allocate_port(session: AsyncSession) -> int:
    settings = get_settings()
    await session.execute(text("SELECT pg_advisory_xact_lock(1410016100)"))
    used = set(await repo.used_ports(session)) | await docker_ports()
    for port in range(settings.deploy_port_start, settings.deploy_port_end + 1):
        if port not in used:
            return port
    raise ValidationFailed("宿主机应用端口池已耗尽（14100–16100）")


async def upsert_target(
    principal: Principal,
    session: AsyncSession,
    project_id: uuid.UUID,
    payload: DeployTargetIn,
) -> DeployTargetOut:
    settings = get_settings()
    project = await project_access.require_project_permission(
        session, principal, project_id, "deploy:execute"
    )
    if project.status == "archived":
        raise ProjectArchived()

    if settings.deploy_url_mode == "https":
        app_host = _https_host(project.id, payload.app_host)
    else:
        app_host = _safe_host(payload.app_host or f"{_slug(project.slug)}.{settings.deploy_base_domain}")
    if await repo.host_taken(
        session, app_host=app_host, exclude_project_id=project.id
    ):
        raise DeployTargetConflict("该域名已被其他项目占用")

    target = await repo.get_target_for_project(
        session, project_id=project.id, team_id=project.team_id, lock=True
    )
    if target is None:
        host_port = await _allocate_port(session)
        target = await repo.create_target(
            session,
            team_id=project.team_id,
            project_id=project.id,
            kind=payload.kind,
            app_host=app_host,
            host_port=host_port,
            port=8080,
            image_ref=payload.image_ref,
            env=payload.env,
            enabled=payload.enabled,
            created_by=principal.user_id,
        )
    else:
        await repo.update_target(
            session,
            target.id,
            host_port=target.host_port or await _allocate_port(session),
            kind=payload.kind,
            app_host=app_host,
            port=8080,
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
        images=[item.tag for item in images if item.status == "succeeded" and not item.removed_at],
        ports_used=await repo.used_ports(session),
        base_domain=settings.deploy_base_domain,
    )


async def deploy(
    principal: Principal,
    session: AsyncSession,
    project_id: uuid.UUID,
    payload: DeploymentIn,
) -> DeploymentOut:
    project = await project_access.require_project_permission(
        session, principal, project_id, "deploy:execute"
    )
    if project.status == "archived":
        raise ProjectArchived()

    target = await repo.get_target_for_project(
        session, project_id=project.id, team_id=project.team_id, lock=True
    )
    if target is None:
        raise DeployTargetNotFound()

    if get_settings().deploy_url_mode == "https":
        _https_host(project.id, target.app_host)
    if target.host_port is None:
        target.host_port = await _allocate_port(session)
    image_ref = await _resolve_image(session, project.id, project.team_id, payload)
    if not await _image_exists(image_ref):
        raise DeployImageMissing()
    if await repo.active_deployment(session, project_id=project.id) is not None:
        raise DeployActive()

    revision = await repo.latest_revision(session, target_id=target.id) + 1
    container_name = _container_name(f"{project.slug[:14]}-{project.id.hex}", revision)
    item = await repo.create_deployment(
        session,
        target_id=target.id,
        project_id=project.id,
        team_id=project.team_id,
        revision=revision,
        image_ref=image_ref,
        container_name=container_name,
        port=8080,
        created_by=principal.user_id,
    )
    await session.commit()
    await session.refresh(item)
    logger.info(
        "deploy_queued",
        extra={"deployment_id": str(item.id), "image": image_ref, "container_port": 8080},
    )
    _schedule(item.id)
    return _deployment_out(item)


async def rollback(
    principal: Principal,
    session: AsyncSession,
    deployment_id: uuid.UUID,
) -> DeploymentOut:
    """回滚到某个历史版本（Day 18，ADR-033）。

    做法是「用旧镜像新开一条部署」而不是重启旧容器：
    * 旧容器可能已经被清理（Day 18 起成功部署会删除上一版容器）；
    * 新记录保留完整审计链，回滚本身也是一次可追溯的部署；
    * 仍然复用项目唯一的 DeployTarget（域名），因此回滚后访问地址不变。
    """
    source = await _get_owned(session, principal, deployment_id)
    project = await project_access.require_project_permission(
        session, principal, source.project_id, "deploy:execute"
    )
    if project.status == "archived":
        raise ProjectArchived()

    target = await repo.get_target_for_project(
        session, project_id=project.id, team_id=project.team_id, lock=True
    )
    if target is None:
        target = await repo.get_target_any(session, target_id=source.target_id)
    if target is None:
        raise DeployTargetNotFound()

    if get_settings().deploy_url_mode == "https":
        _https_host(project.id, target.app_host)
    if not rollback_allowed(
        source.status, is_current=target.last_deployment_id == source.id
    ):
        raise ValidationFailed("只能回滚到历史版本（已部署、已停止或失败的部署）")

    build = await release_repo.get_by_tag(session, team_id=project.team_id, tag=source.image_ref)
    if (not build or build.project_id != project.id or build.removed_at
            or not await _image_exists(source.image_ref)):
        raise DeployImageMissing("该版本的镜像已不在本机，无法回滚")
    if target.host_port is None:
        target.host_port = await _allocate_port(session)

    if await repo.active_deployment(session, project_id=project.id) is not None:
        raise DeployActive()

    revision = await repo.latest_revision(session, target_id=target.id) + 1
    container_name = _container_name(f"{project.slug[:14]}-{project.id.hex}", revision)
    item = await repo.create_deployment(
        session,
        target_id=target.id,
        project_id=project.id,
        team_id=project.team_id,
        revision=revision,
        image_ref=source.image_ref,
        container_name=container_name,
        port=8080,
        created_by=principal.user_id,
        rolled_back_from=source.id,
    )
    await session.commit()
    await session.refresh(item)
    logger.info(
        "deploy_rollback_queued",
        extra={
            "deployment_id": str(item.id),
            "source_deployment_id": str(source.id),
            "image": source.image_ref,
        },
    )
    _schedule(item.id)
    return _deployment_out(item)


async def _image_exists(image_ref: str) -> bool:
    body = await _builder_get("/images/inspect", {"ref": image_ref})
    return bool(body.get("exists"))


async def _resolve_image(
    session: AsyncSession, project_id: uuid.UUID, team_id: uuid.UUID, payload: DeploymentIn
) -> str:
    if payload.build_id is not None:
        build = await release_repo.get_any(session, image_id=payload.build_id)
        if (
            build is None
            or build.project_id != project_id
            or build.team_id != team_id
            or build.removed_at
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
                if item.status == "succeeded" and not item.removed_at and item.tag == payload.image_ref.strip()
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
        team_id = item.team_id
        container_name = item.container_name
        image_ref = item.image_ref
        port = item.port
        env = dict(target.env or {})
        env.setdefault("TZ", get_settings().app_timezone)
        app_host = target.app_host
        host_port = target.host_port
        url = _deployment_url(project_id, app_host, host_port)
        target_id = target.id

    async with _semaphore(), _lock_for(project_id):
        await _update(deployment_id, status="deploying", started_at=datetime.now(UTC))

        # 单实例：先停掉该项目仍在运行的旧容器，避免同端口冲突与流量分裂。
        # old_items 还会在失败时用来把旧版本启动回来（Day 18）。
        old_items: list[tuple[uuid.UUID, str]] = []
        try:
            async with factory() as session:
                for old in await repo.live_deployments(session, project_id=project_id):
                    if old.id == deployment_id:
                        continue
                    old_items.append((old.id, old.container_name))
                    try:
                        body = await _builder_post(
                            "/containers/stop", {"name": old.container_name}
                        )
                        if not body.get("ok"):
                            logger.warning(
                                "deploy_stop_old_failed",
                                extra={"name": old.container_name},
                            )
                    except DeployUnavailable:
                        raise
                    except Exception:  # noqa: BLE001 - 旧容器可能已经不在了
                        logger.warning(
                            "deploy_stop_old_failed", extra={"name": old.container_name}
                        )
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
                "aifactory.team": str(team_id),
                "aifactory.project": str(project_id),
                "aifactory.deployment": str(deployment_id),
            }
            payload = {
                "image": image_ref,
                "name": container_name,
                "port": 8080,
                "host_port": host_port,
                "require_route": get_settings().deploy_url_mode == "https",
                "env": env,
                "labels": labels,
            }
            body = await _builder_post(
                "/containers/run", payload, timeout=get_settings().deploy_request_timeout_seconds
            )
        except DeployUnavailable as exc:
            await _fail_current(
                deployment_id,
                error_code="DEPLOY_UNAVAILABLE",
                log=str(exc.message),
                container_name=container_name,
                old_items=old_items,
            )
            # 已经收敛为 failed，不能再抛给 _run_deploy_safe 覆盖成 DEPLOY_CRASHED。
            return

        if not body.get("ok"):
            await _fail_current(
                deployment_id,
                error_code="DEPLOY_CONTAINER_FAILED",
                log=str(body.get("log") or body.get("error") or "docker run 失败"),
                container_name=container_name,
                old_items=old_items,
            )
            return

        log = str(body.get("log") or "")[:200_000]
        # Current pointer and deploy status become visible in the same transaction.
        async with factory() as session:
            await repo.update_deployment(
                session, deployment_id, status="deployed", url=url, log=log,
                finished_at=datetime.now(UTC),
            )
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
        # 新版本已上线，删除上一版容器与 Traefik 路由文件，只保留当前运行版本。
        if get_settings().deploy_cleanup_old_enabled:
            await _remove_old_versions(old_items)


async def _fail_current(
    deployment_id: uuid.UUID,
    *,
    error_code: str,
    log: str,
    container_name: str,
    old_items: list[tuple[uuid.UUID, str]],
) -> None:
    """新版本启动失败：删除半成品容器，把旧版本恢复运行（Day 18，ADR-034）。"""
    # Keep the active marker until the old version has been restored.
    await _discard_container(container_name)
    await _restore_old(old_items)
    await _update(
        deployment_id,
        status="failed",
        error_code=error_code,
        log=log[:200_000],
        finished_at=datetime.now(UTC),
    )


async def _discard_container(name: str) -> None:
    try:
        body = await _builder_post("/containers/remove", {"name": name}, timeout=120)
        if not body.get("ok"):
            logger.warning(
                "deploy_discard_failed",
                extra={"name": name, "error": body.get("error")},
            )
    except Exception:  # noqa: BLE001 - 清理失败不能掩盖原始失败原因
        logger.warning("deploy_discard_failed", extra={"name": name})


async def _restore_old(old_items: list[tuple[uuid.UUID, str]]) -> None:
    for deployment_id, name in old_items:
        try:
            body = await _builder_post("/containers/start", {"name": name}, timeout=120)
        except Exception:  # noqa: BLE001
            logger.warning("deploy_restore_old_failed", extra={"name": name})
            continue
        if not body.get("ok"):
            logger.warning("deploy_restore_old_failed", extra={"name": name})
            continue
        try:
            await _update(deployment_id, status="deployed", finished_at=None)
        except Exception:  # noqa: BLE001
            logger.exception("deploy_restore_old_record_failed")


async def _remove_old_versions(old_items: list[tuple[uuid.UUID, str]]) -> None:
    for _deployment_id, name in old_items:
        try:
            body = await _builder_post("/containers/remove", {"name": name}, timeout=120)
            if not body.get("ok"):
                logger.warning(
                    "deploy_cleanup_old_failed",
                    extra={"name": name, "error": body.get("error")},
                )
        except Exception:  # noqa: BLE001 - 清理是尽力而为，不影响部署结果
            logger.warning("deploy_cleanup_old_failed", extra={"name": name})


async def _builder_get(
    path: str, params: dict, *, timeout: float | None = None
) -> dict:
    settings = get_settings()
    url = f"{settings.builder_url.rstrip('/')}{path}"
    try:
        async with httpx.AsyncClient(timeout=timeout or 60.0) as client:
            response = await client.get(
                url,
                params=params,
                headers={"X-Builder-Token": settings.builder_token},
            )
    except httpx.HTTPError as exc:
        logger.warning("builder_unavailable", extra={"path": path, "error": str(exc)})
        raise DeployUnavailable() from exc
    try:
        return response.json() if response.content else {}
    except ValueError:
        return {"ok": False, "error": "builder 返回了非 JSON 响应"}


def _is_missing_container(body: dict) -> bool:
    text = f"{body.get('error') or ''} {body.get('log') or ''}"
    return "No such container" in text or "容器不存在" in text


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


async def manage_my_app(
    principal: Principal, session: AsyncSession, deployment_id: uuid.UUID,
    action: Literal["start", "stop", "remove"],
) -> None:
    """Operate a release owned by the caller or managed by their team role."""
    item = await _get_owned(session, principal, deployment_id)
    membership = principal.membership(item.team_id)
    if item.created_by != principal.user_id and membership is None:
        raise DeploymentNotFound()
    if item.created_by != principal.user_id and membership.role not in {"owner", "admin"}:
        raise DeploymentNotFound()
    await project_access.require_project_permission(
        session, principal, item.project_id, "deploy:execute"
    )
    if action == "start":
        await start_deployment(principal, session, item.id)
    elif action == "stop":
        await stop_deployment(principal, session, item.id)
    elif action == "remove":
        target = await lock_instance(session, item)
        if item.status not in ("deployed", "stopped"):
            raise ValidationFailed("该版本不可操作")
        body = await _builder_post("/containers/remove", {"name": item.container_name}, timeout=120)
        if not body.get("ok"):
            raise ValidationFailed("删除容器失败，请稍后重试")
        # Preserve the source, routing configuration, port reservation and rollback history.
        await repo.update_deployment(session, item.id, status="stopped", finished_at=datetime.now(UTC))
        await repo.update_target(session, target.id, last_deployment_id=None, last_deployed_at=None)
        await session.commit()


async def lock_instance(session: AsyncSession, item: Deployment) -> DeployTarget:
    """Recheck the current revision under the deploy/rollback/cleanup lock."""
    target = await repo.get_target_for_project(
        session, project_id=item.project_id, team_id=item.team_id, lock=True
    )
    if not target or item.target_id != target.id or target.last_deployment_id != item.id:
        raise DeploymentNotFound()
    if await repo.active_deployment(session, project_id=item.project_id):
        raise DeployActive()
    await session.refresh(item)
    return target


async def stop_deployment(
    principal: Principal, session: AsyncSession, deployment_id: uuid.UUID
) -> DeploymentOut:
    item = await _get_owned(session, principal, deployment_id)
    await project_access.require_project_permission(
        session, principal, item.project_id, "deploy:execute"
    )
    await lock_instance(session, item)
    if item.status not in ("deployed", "stopped"):
        raise ValidationFailed("只有已部署或已停止的部署可以启停")
    if item.status == "deployed":
        try:
            body = await _builder_post("/containers/stop", {"name": item.container_name})
        except DeployUnavailable:
            raise
        if not body.get("ok") and not _is_missing_container(body):
            raise ValidationFailed(str(body.get("error") or "停止容器失败"))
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
    item = await _get_owned(session, principal, deployment_id)
    await project_access.require_project_permission(
        session, principal, item.project_id, "deploy:execute"
    )
    await lock_instance(session, item)
    if item.status != "stopped":
        raise ValidationFailed("只有已停止的部署可以重新启动")
    # 单实例：只有该版本是当前唯一运行版本时才允许启动，否则会和新版本抢端口。
    live = await repo.live_deployments(session, project_id=item.project_id)
    if any(other.id != item.id for other in live):
        raise ValidationFailed("已有运行中的版本，请先停止它，或直接回滚")
    try:
        body = await _builder_post("/containers/start", {"name": item.container_name})
    except DeployUnavailable:
        raise
    if not body.get("ok"):
        if _is_missing_container(body):
            raise ContainerNotFound("容器已被清理，请用「回滚到此版本」重新部署")
        raise ValidationFailed(str(body.get("error") or "启动容器失败"))
    await repo.update_deployment(
        session,
        item.id,
        status="deployed",
        log=str(body.get("log") or item.log or "")[:200_000],
        finished_at=datetime.now(UTC),
    )
    await repo.update_target(
        session,
        item.target_id,
        last_deployment_id=item.id,
        last_deployed_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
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


async def recover_interrupted() -> int:
    """启动时把上次进程遗留的部署标成失败，返回数量。"""
    from app.core.db import get_session_factory

    async with get_session_factory()() as session:
        count = await repo.recover_interrupted(session)
        await session.commit()
    if count:
        logger.warning("deploy_recovery", extra={"affected_deployments": count})
    return count
