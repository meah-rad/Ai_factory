"""应用装配入口：中间件、异常处理、路由注册、启动自检。

启动顺序（ARCHITECTURE §3.2）：配置校验 → 日志 → 中间件 → 路由。
配置不合法时进程直接退出，不允许「带病启动」。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import health as health_api
from app.api import metrics as metrics_api
from app.api.router import api_router
from app.core.config import get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.sandbox_client import close_sandbox_client
from app.core.errors import register_exception_handlers
from app.modules.m01_users.service import audit_service
from app.modules.m03_agents.service.workspace_port import set_workspace_port
from app.modules.m06_workspace.service import workspace_service
from app.core.logging import get_logger, new_request_id, request_id_ctx, setup_logging
from app.core.redis import close_redis

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()

    if settings.is_production and settings.debug:
        # 生产环境开 debug 会把堆栈直接吐给客户端
        raise RuntimeError("生产环境禁止 DEBUG=true")

    logger.info("app_starting", extra={"config": settings.safe_summary()})

    # 组合根负责把「平台工具」注册进 core.tool_runtime：
    # M03 只认协议，M06 提供文件/Git/命令实现，二者由这里装配（ADR-027）。
    from app.modules.m06_workspace.service import workspace_tools

    workspace_tools.register_workspace_tools()

    # Day 27：上一次进程遗留的图/开发/生产/部署运行会永远挂在 running。
    # 启动时统一标成「被中断」，失败/取消后可按原参数重试；单模块失败不影响启动。
    if settings.recovery_on_startup_enabled:
        from app.modules.m03_agents.service import dev_runner, graph_runner
        from app.modules.m08_release.service import deploy_service
        from app.modules.m12_production.service import production_service

        for name, recover in (
            ("graph", graph_runner.recover),
            ("dev", dev_runner.recover),
            ("production", production_service.recover),
            ("deploy", deploy_service.recover_interrupted),
        ):
            try:
                await recover()
            except Exception:  # noqa: BLE001 - 恢复失败不该阻止服务启动
                logger.exception(f"{name}_recovery_failed")

        try:
            from app.modules.m11_analytics.service import analytics_service

            await analytics_service.backfill_missed(settings.analytics_startup_backfill_days)
        except Exception:  # noqa: BLE001
            logger.exception("analytics_backfill_failed")

    # Day 17：常驻后台任务（不引入 Celery，单机内网够用，ADR-033）。
    background: list[asyncio.Task] = []
    if settings.runtime_sampler_enabled:
        from app.modules.m09_runtime.service import runtime_service

        background.append(
            asyncio.create_task(runtime_service.sampler_loop(), name="runtime-sampler")
        )
    if settings.analytics_ingest_enabled:
        from app.modules.m11_analytics.service import analytics_service

        background.append(
            asyncio.create_task(analytics_service.ingest_loop(), name="analytics-ingest")
        )
    if settings.deploy_patrol_enabled:
        # Day 18：每日清理孤儿容器/路由，并检查 Docker 磁盘水位。
        from app.modules.m08_release.service import deploy_maintenance

        background.append(
            asyncio.create_task(deploy_maintenance.patrol_loop(), name="deploy-patrol")
        )

    yield
    logger.info("app_stopping")

    for task in background:
        task.cancel()
    if background:
        await asyncio.gather(*background, return_exceptions=True)

    await close_sandbox_client()
    await dispose_engine()
    await close_redis()
    logger.info("app_stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    setup_logging(settings.log_level)

    set_workspace_port(workspace_service)

    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=(
            "AI Software Factory V1.0 —— 需求 → PRD → 任务 DAG → 多 Agent 开发 → "
            "测试 → 构建 → 发布。接口规范见仓库 API_CONVENTIONS.md。"
        ),
        docs_url="/api/v1/docs",
        redoc_url=None,
        openapi_url="/api/v1/openapi.json",
        lifespan=lifespan,
    )

    # ---------------- 中间件：request_id 贯穿 + 访问日志 ----------------
    @app.middleware("http")
    async def _request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("X-Request-Id") or new_request_id()
        token = request_id_ctx.set(request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "request_failed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            raise
        else:
            duration_ms = (time.perf_counter() - started) * 1000
            response.headers["X-Request-Id"] = request_id
            response.headers["X-Response-Time-Ms"] = f"{duration_ms:.1f}"
            # 显式声明 charset：不少客户端（含 Windows PowerShell 5.1 的
            # Invoke-RestMethod）在 content-type 未带 charset 时按 ISO-8859-1
            # 解码 JSON，中文和越南语会被存成乱码。
            content_type = response.headers.get("content-type", "")
            if content_type.startswith("application/json") and "charset" not in content_type:
                response.headers["content-type"] = f"{content_type}; charset=utf-8"
            logger.info(
                "request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round(duration_ms, 1),
                },
            )
            return response
        finally:
            request_id_ctx.reset(token)

    # ---------------- 审计：所有变更请求落 m01_audit_logs ----------------
    @app.middleware("http")
    async def _audit_mutations(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        if request.method not in audit_service.MUTATING_METHODS:
            return response
        path = request.url.path
        if path.startswith("/api/v1"):
            path = path[7:]
        # 登录由 auth 路由显式记录（成功/失败都要记，且要带邮箱）。
        if path == "/auth/login":
            return response
        principal = getattr(request.state, "principal", None)
        forwarded = request.headers.get("x-forwarded-for")
        ip = forwarded.split(",")[0].strip() if forwarded else (
            request.client.host if request.client else None
        )
        try:
            async with get_session_factory()() as session:
                await audit_service.record(
                    session,
                    team_id=getattr(principal, "active_team_id", None),
                    user_id=getattr(principal, "user_id", None),
                    user_email=getattr(principal, "email", None),
                    action=audit_service.classify(request.method, path),
                    method=request.method,
                    path=path[:512],
                    status_code=response.status_code,
                    ip=ip,
                )
        except Exception:  # 审计失败不影响业务响应
            logger.warning(
                "audit_write_failed",
                extra={"method": request.method, "path": path},
            )
        return response

    # ---------------- CORS ----------------
    # 生产走同源反向代理（Next rewrite / Traefik），因此这里只服务本地开发。
    if not settings.is_production:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.allowed_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=["X-Request-Id", "X-Response-Time-Ms"],
        )

    # ---------------- 异常处理 ----------------
    register_exception_handlers(app)

    # ---------------- 路由 ----------------
    # 根级 /health 给 Docker healthcheck 与负载均衡用；/api/v1/health 给前端用
    app.include_router(health_api.router)
    app.include_router(metrics_api.router)
    app.include_router(api_router)

    @app.get("/", include_in_schema=False)
    async def root() -> JSONResponse:
        return JSONResponse(
            {
                "name": settings.app_name,
                "version": __version__,
                "environment": settings.environment,
                "docs": "/api/v1/docs",
                "health": "/health",
            }
        )

    return app


app = create_app()
