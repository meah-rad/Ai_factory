"""M08 部署运维：孤儿巡检与磁盘水位（Day 18，ADR-034）。

部署成功时 backend 会主动删除上一版容器与 Traefik 路由；但进程崩溃、
手工操作或历史遗留仍可能留下没人引用的容器。这里每天做一次对账：

* 容器：所有 `aif-app-*` 中，不在「仍应存在」清单里的都删除；
* 路由：动态目录里没有对应容器的 `.yml` / `.yml.off` 都删除；
* 磁盘：读取 Docker 磁盘水位，超过阈值只告警，不自动删镜像——
  镜像可能仍被历史部署引用，自动 prune 会让回滚失败。
"""

from __future__ import annotations

import asyncio

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.errors import DeployUnavailable
from app.core.logging import get_logger
from app.modules.m08_release.models.deploy import ACTIVE_DEPLOY_STATUSES, Deployment, DeployTarget

logger = get_logger(__name__)

KEEP_STATUSES = ("deployed", *ACTIVE_DEPLOY_STATUSES)


async def _builder_get(path: str, params: dict | None = None, *, timeout: float = 60) -> dict:
    settings = get_settings()
    url = f"{settings.builder_url.rstrip('/')}{path}"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(
                url,
                params=params or {},
                headers={"X-Builder-Token": settings.builder_token},
            )
    except httpx.HTTPError as exc:
        logger.warning("builder_unavailable", extra={"path": path, "error": str(exc)})
        raise DeployUnavailable() from exc
    try:
        return response.json() if response.content else {}
    except ValueError:
        return {"ok": False, "error": "builder 返回了非 JSON 响应"}


async def _builder_post(path: str, payload: dict, *, timeout: float = 120) -> dict:
    settings = get_settings()
    url = f"{settings.builder_url.rstrip('/')}{path}"
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                url,
                json=payload,
                headers={"X-Builder-Token": settings.builder_token},
            )
    except httpx.HTTPError as exc:
        logger.warning("builder_unavailable", extra={"path": path, "error": str(exc)})
        raise DeployUnavailable() from exc
    try:
        return response.json() if response.content else {}
    except ValueError:
        return {"ok": False, "error": "builder 返回了非 JSON 响应"}


async def _keep_names(session: AsyncSession) -> list[str]:
    stmt = select(Deployment.container_name).where(
        Deployment.status.in_(KEEP_STATUSES)
        | Deployment.id.in_(select(DeployTarget.last_deployment_id))
    )
    return [name for name in await session.scalars(stmt) if name]


async def patrol(*, apply: bool) -> dict:
    """执行一次对账。apply=False 时只报告，不删除。"""
    factory = get_session_factory()
    async with factory() as session:
        keep = await _keep_names(session)

    body = await _builder_post(
        "/maintenance/orphans", {"keep": keep, "apply": apply}, timeout=300
    )
    if not body.get("ok"):
        raise DeployUnavailable(message=str(body.get("error") or "孤儿巡检失败"))

    result = {
        "dry_run": bool(body.get("dry_run", not apply)),
        "kept": len(keep),
        "containers": body.get("containers") or [],
        "routes": body.get("routes") or [],
        "removed_containers": body.get("removed_containers") or [],
        "removed_routes": body.get("removed_routes") or [],
    }
    logger.info(
        "deploy_patrol_result",
        extra={
            "dry_run": result["dry_run"],
            "kept": result["kept"],
            "orphan_containers": len(result["containers"]),
            "orphan_routes": len(result["routes"]),
            "removed_containers": len(result["removed_containers"]),
            "removed_routes": len(result["removed_routes"]),
        },
    )
    return result


async def disk_status() -> dict:
    body = await _builder_get("/system/disk")
    if not body.get("ok"):
        raise DeployUnavailable(message=str(body.get("error") or "读取磁盘失败"))
    settings = get_settings()
    percent = float((body.get("disk") or {}).get("percent") or 0)
    if percent >= settings.deploy_disk_alert_percent:
        # 只告警：自动删镜像会让历史版本无法回滚（DECISIONS-2026-12-04 §4）。
        logger.warning(
            "deploy_disk_high",
            extra={"percent": percent, "threshold": settings.deploy_disk_alert_percent},
        )
    return body


async def patrol_loop() -> None:
    """后台每日巡检任务；启动后延迟一段时间再跑，避免和启动期部署抢资源。"""
    settings = get_settings()
    if not settings.deploy_patrol_enabled:
        logger.info("deploy_patrol_disabled")
        return
    if settings.deploy_patrol_initial_delay_seconds:
        await asyncio.sleep(settings.deploy_patrol_initial_delay_seconds)
    while True:
        try:
            await patrol(apply=True)
            await disk_status()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 周期任务不能因为一次失败就退出
            logger.exception("deploy_patrol_failed")
        await asyncio.sleep(settings.deploy_patrol_interval_seconds)
