"""M08 发布中心：Dockerfile 生成与镜像构建编排（Day 15，ADR-031）。

分工：
* 本模块只做「模板 + 状态机 + 日志」，真正的 `docker build` 在 builder 容器里；
* backend 不持有 docker.sock，避免任何 API/RCE 漏洞直接等于宿主机 root。

版本号规则：每个项目自增 `v1, v2, …`，tag 为 `aifactory/apps/<slug>:vN`。
同一项目同一时刻只允许一个 pending/building 的构建。
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import (
    BuildActive,
    BuildNotFound,
    BuilderUnavailable,
    ProjectArchived,
    ProjectNotFound,
    TeamRequired,
    WorkspaceFileNotFound,
)
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.core.sandbox_client import run_command
from app.modules.m02_projects.models.project import Project
from app.modules.m06_workspace.service.workspace_service import (
    normalize_relative,
    workspace_root_dir,
)
from app.modules.m08_release.models.image import BuildImage
from app.modules.m08_release.repo import release_repo
from app.modules.m08_release.schemas.release import (
    BuildImageOut,
    DockerfilePreviewOut,
)

logger = logging.getLogger(__name__)

MAX_LOG_CHARS = 200_000
STACKS = ("python", "node", "static", "unknown")

# 每个项目串行构建：同一份工作区被两个 build 同时读，Dockerfile 可能刚被改到一半。
_project_locks: dict[uuid.UUID, asyncio.Lock] = {}
_locks_guard = asyncio.Lock()


def detect_stack(root: Path) -> str:
    """按「最可信的清单文件」判断技术栈。"""
    if (root / "package.json").is_file():
        return "node"
    if (
        (root / "requirements.txt").is_file()
        or (root / "pyproject.toml").is_file()
        or any(root.glob("*.py"))
    ):
        return "python"
    if (root / "index.html").is_file():
        return "static"
    return "unknown"


def render_dockerfile(stack: str, *, slug: str) -> str:
    """生成最小可用 Dockerfile。所有模板都监听 8080，Day 16 的路由只认这个端口。"""
    if stack == "python":
        return (
            "FROM python:3.12-slim-bookworm\n"
            "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1\n"
            "WORKDIR /app\n"
            "COPY requirements.txt /app/requirements.txt\n"
            "RUN pip install --no-cache-dir -r requirements.txt\n"
            "COPY . /app\n"
            "EXPOSE 8080\n"
            'CMD ["python", "app.py"]\n'
        )
    if stack == "node":
        return (
            "FROM node:22-alpine AS build\n"
            "WORKDIR /app\n"
            "COPY package*.json ./\n"
            "RUN npm ci\n"
            "COPY . .\n"
            "RUN npm run build --if-present\n"
            "\n"
            "FROM node:22-alpine\n"
            "WORKDIR /app\n"
            "ENV NODE_ENV=production PORT=8080\n"
            "COPY --from=build /app ./\n"
            "RUN npm prune --omit=dev\n"
            "EXPOSE 8080\n"
            'CMD ["npm", "start"]\n'
        )
    if stack == "static":
        return (
            "FROM nginx:1.27-alpine\n"
            "COPY . /usr/share/nginx/html\n"
            "RUN printf 'server {\\n"
            "  listen 8080;\\n"
            "  root /usr/share/nginx/html;\\n"
            "  index index.html;\\n"
            "  location / { try_files $uri $uri/ /index.html; }\\n"
            "}\\n' > /etc/nginx/conf.d/default.conf\n"
            "EXPOSE 8080\n"
        )
    return (
        "# 平台无法识别技术栈（没有 package.json / requirements.txt / *.py / index.html）。\n"
        "# 请在项目根目录放一个 Dockerfile，或补齐依赖清单后重新构建。\n"
        "FROM alpine:3.20\n"
        "WORKDIR /app\n"
        "COPY . /app\n"
        'CMD ["sh", "-c", "echo 请在工作区提供 Dockerfile或启动命令 && sleep 3600"]\n'
    )


def read_dockerfiles(root: Path, *, slug: str) -> tuple[str, str, str]:
    """返回 (相对路径, 来源, Dockerfile 文本)。仓库自带优先，避免平台覆盖用户意图。"""
    for relative in ("Dockerfile", "docker/Dockerfile"):
        candidate = root / relative
        if candidate.is_file():
            return relative, "workspace", candidate.read_text(encoding="utf-8", errors="replace")
    stack = detect_stack(root)
    return "Dockerfile", "generated", render_dockerfile(stack, slug=slug)


def _tag(slug: str, version: int) -> str:
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in slug.lower())
    safe = safe.strip("-_") or "app"
    return f"aifactory/apps/{safe}:v{version}"


async def _load_project(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID
) -> Project:
    if principal.active_team_id is None:
        raise TeamRequired()
    from app.modules.m02_projects.repo import project_repo as repo

    project = await repo.get(session, project_id=project_id, team_id=principal.active_team_id)
    if project is None:
        raise ProjectNotFound()
    return project


async def _team_slug(session: AsyncSession, project: Project) -> str:
    from app.modules.m01_users.repo import team_repo

    team = await team_repo.get(session, project.team_id)
    if team is None:
        raise TeamRequired()
    return team.slug


async def dockerfile_preview(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID
) -> DockerfilePreviewOut:
    require_permission(principal, "project:read")
    project = await _load_project(session, principal, project_id)
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    path, source, text = read_dockerfiles(root, slug=project.slug)
    return DockerfilePreviewOut(
        path=path,
        source=source,
        stack="workspace" if source == "workspace" else detect_stack(root),
        dockerfile=text,
    )


async def _commit_sha(root: Path) -> str | None:
    try:
        result = await run_command(
            cwd=str(root), argv=["git", "rev-parse", "--short", "HEAD"], timeout_seconds=15
        )
    except Exception:  # noqa: BLE001 - 版本标识是锦上添花，取不到不该阻断构建
        return None
    if result.exit_code != 0:
        return None
    value = (result.stdout or "").strip()
    return value[:64] or None


async def start_build(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID
) -> BuildImageOut:
    require_permission(principal, "project:write")
    project = await _load_project(session, principal, project_id)
    if project.status == "archived":
        raise ProjectArchived()

    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    if not (root / ".git").is_dir():
        raise WorkspaceFileNotFound("工作区尚未初始化，请先初始化工作区再构建")

    # Serialize the active-build check with per-project storage cleanup.
    await session.scalar(select(Project.id).where(Project.id == project_id).with_for_update())
    if await release_repo.active_build(session, project_id=project_id) is not None:
        raise BuildActive()

    path, source, dockerfile = read_dockerfiles(root, slug=project.slug)
    version = await release_repo.latest_version(session, project_id=project_id) + 1
    tag = _tag(project.slug, version)
    sha = await _commit_sha(root)
    image = await release_repo.create_image(
        session,
        team_id=project.team_id,
        project_id=project.id,
        version=version,
        tag=tag,
        commit_sha=sha,
        dockerfile=dockerfile,
        status="pending",
        created_by=principal.user_id,
    )
    await session.commit()
    await session.refresh(image)
    logger.info("build_queued", extra={"build_id": str(image.id), "tag": tag, "source": source})
    schedule_build(image.id)
    return _build_out(image)


def schedule_build(build_id: uuid.UUID) -> None:
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        logger.warning("build_schedule_no_loop", extra={"build_id": str(build_id)})
        return
    loop.create_task(_run_build_safe(build_id))


async def _run_build_safe(build_id: uuid.UUID) -> None:
    """后台任务兜底：任何未预期异常都要把构建落到 failed，不能停在 building。"""
    try:
        await _run_build(build_id)
    except Exception as exc:  # noqa: BLE001 - 后台任务必须自己收尾
        logger.exception("build_crashed", extra={"build_id": str(build_id)})
        try:
            from app.core.db import get_session_factory

            factory = get_session_factory()
            async with factory() as session:
                image = await release_repo.get_any(session, image_id=build_id)
                project_id = image.project_id if image is not None else build_id
                await _update(
                    build_id,
                    project_id=project_id,
                    status="failed",
                    error_code="BUILD_CRASHED",
                    build_log=f"构建器内部错误：{exc}",
                    finished=True,
                )
        except Exception:  # noqa: BLE001 - 兜底失败只能记录
            logger.exception("build_crash_record_failed", extra={"build_id": str(build_id)})


async def _lock_for(project_id: uuid.UUID) -> asyncio.Lock:
    async with _locks_guard:
        lock = _project_locks.get(project_id)
        if lock is None:
            lock = asyncio.Lock()
            _project_locks[project_id] = lock
        return lock


async def _update(
    build_id: uuid.UUID,
    *,
    project_id: uuid.UUID,
    status: str,
    build_log: str | None = None,
    image_id: str | None = None,
    size_bytes: int = 0,
    duration_ms: int = 0,
    error_code: str | None = None,
    finished: bool = False,
) -> None:
    from app.core.db import get_session_factory

    factory = get_session_factory()
    async with factory() as session:
        fields: dict[str, object] = {"status": status}
        if build_log is not None:
            fields["build_log"] = build_log[:MAX_LOG_CHARS]
        if image_id is not None:
            fields["image_id"] = image_id
        if size_bytes:
            fields["size_bytes"] = size_bytes
        if duration_ms:
            fields["duration_ms"] = duration_ms
        fields["error_code"] = error_code
        if finished:
            from datetime import datetime, timezone

            fields["finished_at"] = datetime.now(timezone.utc)
        await release_repo.update_image(session, build_id, **fields)
        await session.commit()


async def _run_build(build_id: uuid.UUID) -> None:
    from app.core.db import get_session_factory

    settings = get_settings()
    factory = get_session_factory()
    started = time.monotonic()
    async with factory() as session:
        image = await release_repo.get_any(session, image_id=build_id)
    if image is None:
        return
    project_id = image.project_id

    lock = await _lock_for(project_id)
    async with lock:
        await _update(build_id, project_id=project_id, status="building")
        async with factory() as session:
            image = await release_repo.get_any(session, image_id=build_id)
            if image is None:
                return
            project = await session.get(Project, image.project_id)
            if project is None:
                await _update(
                    build_id,
                    project_id=project_id,
                    status="failed",
                    error_code="BUILD_FAILED",
                    build_log="项目不存在",
                    finished=True,
                )
                return
            team_slug = await _team_slug(session, project)
            root = workspace_root_dir(team_slug, project.slug)
            payload = {
                "context": str(root),
                "dockerfile": "Dockerfile",
                "tag": image.tag,
                "labels": {
                    "aifactory.team": str(image.team_id),
                    "aifactory.project": str(image.project_id),
                    "aifactory.build": str(image.id),
                    "aifactory.version": str(image.version),
                },
            }
            if not (root / "Dockerfile").is_file():
                # 工作区没有自带 Dockerfile：生成一份写回去，日志里也留痕，便于复现。
                generated = root / "Dockerfile"
                try:
                    generated.write_text(image.dockerfile, encoding="utf-8")
                except OSError as exc:
                    await _update(
                        build_id,
                        project_id=project_id,
                        status="failed",
                        error_code="BUILD_FAILED",
                        build_log=f"写入生成的 Dockerfile 失败：{exc}",
                        finished=True,
                    )
                    return
                payload["dockerfile"] = "Dockerfile"

    headers = {"X-Builder-Token": settings.builder_token}
    try:
        async with httpx.AsyncClient(timeout=settings.builder_request_timeout_seconds) as client:
            response = await client.post(
                f"{settings.builder_url.rstrip('/')}/build", json=payload, headers=headers
            )
        body = response.json() if response.content else {}
    except httpx.HTTPError as exc:
        await _update(
            build_id,
            project_id=project_id,
            status="failed",
            error_code="BUILDER_UNAVAILABLE",
            build_log=f"无法连接构建器：{exc}",
            finished=True,
        )
        raise BuilderUnavailable() from exc

    duration_ms = int((time.monotonic() - started) * 1000)
    if response.status_code == 200 and body.get("ok"):
        await _update(
            build_id,
            project_id=project_id,
            status="succeeded",
            build_log=str(body.get("log", "")),
            image_id=str(body.get("image_id", ""))[:128] or None,
            size_bytes=int(body.get("size_bytes", 0) or 0),
            duration_ms=int(body.get("duration_ms", duration_ms) or duration_ms),
            error_code=None,
            finished=True,
        )
        logger.info("build_succeeded", extra={"build_id": str(build_id)})
        return

    await _update(
        build_id,
        project_id=project_id,
        status="failed",
        build_log=str(body.get("log", ""))[:MAX_LOG_CHARS],
        duration_ms=duration_ms,
        error_code="BUILD_FAILED",
        finished=True,
    )


def _build_out(image: BuildImage) -> BuildImageOut:
    return BuildImageOut(
        id=image.id,
        team_id=image.team_id,
        project_id=image.project_id,
        removed_at=image.removed_at,
        version=image.version,
        tag=image.tag,
        commit_sha=image.commit_sha,
        status=image.status,
        error_code=image.error_code,
        image_id=image.image_id,
        size_bytes=image.size_bytes,
        duration_ms=image.duration_ms,
        created_at=image.created_at,
        finished_at=image.finished_at,
        build_log=image.build_log or "",
    )


async def list_builds(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID, *, limit: int = 20
) -> list[BuildImageOut]:
    require_permission(principal, "project:read")
    project = await _load_project(session, principal, project_id)
    images = await release_repo.list_for_project(
        session, team_id=project.team_id, project_id=project.id, limit=limit
    )
    return [_build_out(image) for image in images]


async def get_build(
    session: AsyncSession, principal: Principal, build_id: uuid.UUID
) -> BuildImageOut:
    require_permission(principal, "project:read")
    if principal.active_team_id is None:
        raise TeamRequired()
    image = await release_repo.get_image(
        session, image_id=build_id, team_id=principal.active_team_id
    )
    if image is None:
        raise BuildNotFound()
    return _build_out(image)
