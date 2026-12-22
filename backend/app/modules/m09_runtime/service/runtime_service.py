"""M09 运行管理服务：容器状态、采样、日志、重启（Day 17，ADR-033）。

状态与资源都从 builder 拿（backend 没有 docker.sock）；采样落库后按保留期清理。
异常规则是显式阈值，不做机器学习：容器不在跑、重启过、CPU/内存超阈值。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import (
    BuilderUnavailable,
    ContainerNotFound,
    DeployActive,
    DeploymentNotFound,
    ProjectNotFound,
    TeamRequired,
    ValidationFailed,
)
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m08_release.models.deploy import Deployment
from app.modules.m08_release.repo import deploy_repo
from app.modules.m08_release.service.deploy_service import lock_instance
from app.modules.m09_runtime.repo import runtime_repo
from app.modules.m09_runtime.schemas.runtime import (
    ContainerStatOut,
    LogEntryOut,
    LogListOut,
    RuntimeContainerOut,
    RuntimeOverviewOut,
)

logger = logging.getLogger(__name__)

MAX_LOG_CHARS = 8000
MAX_TAIL = 500
CPU_ALERT_PCT = 80.0
MEM_ALERT_MB = 512.0
#: 同一容器两次自动重启之间的冷却，避免崩溃循环里反复拉起。
CONTAINER_RESTART_COOLDOWN_SECONDS = 300
_last_restart: dict[uuid.UUID, datetime] = {}


def parse_log_line(line: str) -> tuple[datetime | None, str]:
    """解析 `docker logs --timestamps` 的行（RFC3339Nano + 正文）。

    解析不出时间戳时返回 (None, 原行)，不丢日志。
    """
    text = line.rstrip("\r\n")
    if not text:
        return None, ""
    token, _, rest = text.partition(" ")
    if not token or "T" not in token:
        return None, text
    candidate = token.replace("Z", "+00:00")
    if "." in candidate:
        head, _, tail = candidate.partition(".")
        digits = ""
        suffix = ""
        for index, char in enumerate(tail):
            if char.isdigit():
                digits += char
            else:
                suffix = tail[index:]
                break
        candidate = f"{head}.{digits[:6]}{suffix}" if digits else candidate
    try:
        return datetime.fromisoformat(candidate), rest
    except ValueError:
        return None, text


def evaluate_anomalies(
    *, status: str, restart_count: int, cpu_pct: float, mem_mb: float
) -> list[str]:
    """显式阈值（不是 ML），返回给前端展示的异常码列表。"""
    anomalies: list[str] = []
    if status != "running":
        anomalies.append("container_not_running")
    if restart_count > 0:
        anomalies.append("container_restarted")
    if cpu_pct >= CPU_ALERT_PCT:
        anomalies.append("cpu_high")
    if mem_mb >= MEM_ALERT_MB:
        anomalies.append("memory_high")
    return anomalies


def should_auto_restart(
    *,
    deployment_status: str,
    container_exists: bool,
    container_status: str,
    last_attempt: datetime | None,
    now: datetime,
    cooldown_seconds: int = CONTAINER_RESTART_COOLDOWN_SECONDS,
) -> bool:
    """已部署容器的进程退出/死亡时自动拉起；冷却期内不重复。"""
    if deployment_status != "deployed" or not container_exists:
        return False
    if container_status in ("running", "restarting", "created", "paused"):
        return False
    if last_attempt is not None:
        elapsed = (now - last_attempt).total_seconds()
        if elapsed < cooldown_seconds:
            return False
    return True


async def _builder_get(path: str, params: dict[str, object]) -> dict:
    settings = get_settings()
    url = f"{settings.builder_url.rstrip('/')}{path}"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.get(
                url, params=params, headers={"X-Builder-Token": settings.builder_token}
            )
    except httpx.HTTPError as exc:
        logger.warning("builder_unavailable", extra={"path": path, "error": str(exc)})
        raise BuilderUnavailable() from exc
    try:
        return response.json() if response.content else {}
    except ValueError:
        return {"ok": False, "error": "builder 返回了非 JSON 响应"}


async def _builder_post(path: str, payload: dict) -> dict:
    settings = get_settings()
    url = f"{settings.builder_url.rstrip('/')}{path}"
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                url, json=payload, headers={"X-Builder-Token": settings.builder_token}
            )
    except httpx.HTTPError as exc:
        logger.warning("builder_unavailable", extra={"path": path, "error": str(exc)})
        raise BuilderUnavailable() from exc
    try:
        return response.json() if response.content else {}
    except ValueError:
        return {"ok": False, "error": "builder 返回了非 JSON 响应"}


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


async def _inspect(container_name: str) -> dict:
    body = await _builder_get("/containers/inspect", {"name": container_name})
    if not body or not body.get("ok"):
        return {}
    return body


async def _stats(container_name: str) -> dict:
    body = await _builder_get("/containers/stats", {"name": container_name})
    return body if body.get("ok") else {}


async def _runtime_item(
    session: AsyncSession, item: Deployment, *, inspect: dict, stat: dict, db_stat
) -> RuntimeContainerOut:
    cpu_pct = float(db_stat.cpu_pct) if db_stat else float(stat.get("cpu_pct") or 0.0)
    mem_mb = float(db_stat.mem_mb) if db_stat else float(stat.get("mem_mb") or 0.0)
    status = str(inspect.get("status") or "unknown")
    return RuntimeContainerOut(
        deployment_id=item.id,
        container_name=item.container_name,
        image_ref=item.image_ref,
        revision=item.revision,
        url=item.url,
        port=item.port,
        deployment_status=item.status,
        container_status=status,
        exit_code=int(inspect.get("exit_code") or 0),
        restart_count=int(inspect.get("restart_count") or 0),
        started_at=str(inspect.get("started_at") or ""),
        cpu_pct=round(cpu_pct, 2),
        mem_mb=round(mem_mb, 2),
        anomalies=evaluate_anomalies(
            status=status,
            restart_count=int(inspect.get("restart_count") or 0),
            cpu_pct=cpu_pct,
            mem_mb=mem_mb,
        ),
    )


async def overview(
    principal: Principal, session: AsyncSession, project_id: uuid.UUID
) -> RuntimeOverviewOut:
    require_permission(principal, "project:read")
    await _load_project(session, principal, project_id)
    team_id = principal.active_team_id
    if team_id is None:
        raise ValidationFailed("请先选择团队")
    deployments = await runtime_repo.live_for_project(
        session, team_id=team_id, project_id=project_id
    )
    items = []
    for item in deployments:
        inspect = await _inspect(item.container_name)
        stat = await _stats(item.container_name)
        db_stat = await runtime_repo.latest_stat(session, deployment_id=item.id)
        items.append(
            await _runtime_item(session, item, inspect=inspect, stat=stat, db_stat=db_stat)
        )
    return RuntimeOverviewOut(items=items, sampled_at=datetime.now(UTC))


async def sample_project(
    principal: Principal, session: AsyncSession, project_id: uuid.UUID
) -> RuntimeOverviewOut:
    """手动采样一次（前端「刷新」与巡检任务共用）。"""
    require_permission(principal, "project:read")
    await _load_project(session, principal, project_id)
    team_id = principal.active_team_id
    if team_id is None:
        raise ValidationFailed("请先选择团队")
    deployments = await runtime_repo.live_for_project(
        session, team_id=team_id, project_id=project_id
    )
    items = []
    for item in deployments:
        inspect = await _inspect(item.container_name)
        stat = await _stats(item.container_name)
        if stat:
            row = await runtime_repo.add_stat(
                session,
                team_id=team_id,
                project_id=project_id,
                deployment_id=item.id,
                container_name=item.container_name,
                cpu_pct=float(stat.get("cpu_pct") or 0.0),
                mem_mb=float(stat.get("mem_mb") or 0.0),
                net_rx_mb=float(stat.get("net_rx_mb") or 0.0),
                net_tx_mb=float(stat.get("net_tx_mb") or 0.0),
            )
            await session.commit()
        else:
            row = await runtime_repo.latest_stat(session, deployment_id=item.id)
        items.append(
            await _runtime_item(session, item, inspect=inspect, stat=stat, db_stat=row)
        )
    return RuntimeOverviewOut(items=items, sampled_at=datetime.now(UTC))


async def recent_stats(
    principal: Principal,
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    deployment_id: uuid.UUID | None = None,
    limit: int = 100,
) -> list[ContainerStatOut]:
    require_permission(principal, "project:read")
    await _load_project(session, principal, project_id)
    team_id = principal.active_team_id
    if team_id is None:
        raise ValidationFailed("请先选择团队")
    rows = await runtime_repo.list_stats(
        session,
        team_id=team_id,
        project_id=project_id,
        deployment_id=deployment_id,
        limit=max(1, min(limit, 500)),
    )
    return [ContainerStatOut.model_validate(row) for row in rows]


async def _owned(
    session: AsyncSession, principal: Principal, deployment_id: uuid.UUID
) -> Deployment:
    item = await deploy_repo.get_deployment(
        session, deployment_id=deployment_id, team_id=principal.active_team_id or uuid.uuid4()
    )
    if item is None:
        raise ContainerNotFound("部署不存在")
    return item


async def logs(
    principal: Principal,
    session: AsyncSession,
    deployment_id: uuid.UUID,
    *,
    tail: int = 200,
) -> LogListOut:
    require_permission(principal, "project:read")
    item = await _owned(session, principal, deployment_id)
    body = await _builder_get(
        "/containers/logs", {"name": item.container_name, "tail": max(1, min(tail, MAX_TAIL))}
    )
    if not body or not body.get("ok"):
        raise ContainerNotFound(str(body.get("error") or "容器不存在"))
    text = str(body.get("log") or "")
    entries: list[tuple[datetime | None, str, str]] = []
    truncated = False
    for line in text.splitlines()[-MAX_TAIL:]:
        ts, message = parse_log_line(line)
        if not message:
            continue
        if len(message) > MAX_LOG_CHARS:
            message = message[:MAX_LOG_CHARS]
            truncated = True
        entries.append((ts, "stdout", message))
    await runtime_repo.add_log_entries(
        session,
        team_id=item.team_id,
        project_id=item.project_id,
        deployment_id=item.id,
        container_name=item.container_name,
        entries=entries,
    )
    await session.commit()
    saved = await runtime_repo.list_logs(session, deployment_id=item.id, limit=MAX_TAIL)
    return LogListOut(
        deployment_id=item.id,
        container_name=item.container_name,
        items=[
            LogEntryOut(
                id=row.id,
                ts=row.ts,
                stream=row.stream,
                message=row.message,
            )
            for row in saved
        ],
        truncated=truncated,
    )


async def restart(
    principal: Principal, session: AsyncSession, deployment_id: uuid.UUID
) -> RuntimeContainerOut:
    require_permission(principal, "project:write")
    item = await _owned(session, principal, deployment_id)
    await lock_instance(session, item)
    if item.status not in ("deployed", "stopped"):
        raise ValidationFailed("只有已部署或已停止的容器可以重启")
    body = await _builder_post("/containers/restart", {"name": item.container_name})
    if not body or not body.get("ok"):
        raise BuilderUnavailable(str(body.get("error") or "builder 重启失败"))
    if item.status == "stopped":
        await deploy_repo.update_deployment(
            session, item.id, status="deployed", finished_at=datetime.now(UTC)
        )
        await session.commit()
        await session.refresh(item)
    inspect = await _inspect(item.container_name)
    stat = await _stats(item.container_name)
    row = await runtime_repo.latest_stat(session, deployment_id=item.id)
    return await _runtime_item(session, item, inspect=inspect, stat=stat, db_stat=row)


async def _sample_all() -> None:
    from app.core.db import get_session_factory

    factory = get_session_factory()
    async with factory() as session:
        deployments = await runtime_repo.all_live_deployments(session)
        for item in deployments:
            try:
                inspect = await _inspect(item.container_name)
                now = datetime.now(UTC)
                if should_auto_restart(
                    deployment_status=item.status,
                    container_exists=bool(inspect),
                    container_status=str(inspect.get("status") or "unknown"),
                    last_attempt=_last_restart.get(item.id),
                    now=now,
                ):
                    # The sample may predate a manual stop, deletion or new release.
                    # Recheck under the same target lock and release it before sampling other apps.
                    try:
                        await lock_instance(session, item)
                        if item.status != "deployed" or item.container_removed_at:
                            continue
                        body = await _builder_post(
                            "/containers/restart", {"name": item.container_name}
                        )
                    except (DeploymentNotFound, DeployActive):
                        continue
                    finally:
                        await session.commit()
                    _last_restart[item.id] = now
                    logger.warning(
                        "container_auto_restarted",
                        extra={
                            "deployment_id": str(item.id),
                            "container": item.container_name,
                            "ok": bool(body and body.get("ok")),
                        },
                    )
                stat = await _stats(item.container_name)
                if stat:
                    await runtime_repo.add_stat(
                        session,
                        team_id=item.team_id,
                        project_id=item.project_id,
                        deployment_id=item.id,
                        container_name=item.container_name,
                        cpu_pct=float(stat.get("cpu_pct") or 0.0),
                        mem_mb=float(stat.get("mem_mb") or 0.0),
                        net_rx_mb=float(stat.get("net_rx_mb") or 0.0),
                        net_tx_mb=float(stat.get("net_tx_mb") or 0.0),
                    )
                    await session.commit()
            except Exception as exc:  # noqa: BLE001 - 单个容器失败不影响其它
                logger.warning("runtime_sample_failed", extra={"error": str(exc)})
        await runtime_repo.prune(
            session, stat_days=get_settings().runtime_retention_days, log_days=14
        )
        await session.commit()


async def sampler_loop() -> None:
    settings = get_settings()
    if not settings.runtime_sampler_enabled:
        logger.info("runtime_sampler_disabled")
        return
    while True:
        try:
            await _sample_all()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("runtime_sampler_error", extra={"error": str(exc)})
        await asyncio.sleep(settings.runtime_sample_interval_seconds)
