"""系统健康检查。

注意：本接口刻意**不使用**统一错误包（API_CONVENTIONS §3.3），因为它不是业务错误，
而是诊断信息 —— 依赖不可用时返回 503 + 各子项状态，便于 Docker healthcheck 与前端
分别定位「是数据库挂了还是 Redis 挂了」。
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.db import check_database
from app.core.redis import check_redis

router = APIRouter(tags=["System"])


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    environment: str
    checks: dict[str, str] = Field(description="各依赖的连通性：ok / failed")
    latency_ms: dict[str, float] = Field(description="各依赖探活耗时（毫秒）")


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="健康检查（含数据库与 Redis 连通性）",
    responses={503: {"description": "依赖不可用（status=degraded）"}},
)
async def health() -> JSONResponse:
    settings = get_settings()

    db_ok, db_ms = await check_database()
    redis_ok, redis_ms = await check_redis()

    healthy = db_ok and redis_ok
    body = HealthResponse(
        status="ok" if healthy else "degraded",
        version=settings.app_version,
        environment=settings.environment,
        checks={
            "database": "ok" if db_ok else "failed",
            "redis": "ok" if redis_ok else "failed",
        },
        latency_ms={
            "database": round(db_ms, 2),
            "redis": round(redis_ms, 2),
        },
    )
    return JSONResponse(
        status_code=200 if healthy else 503,
        content=body.model_dump(),
    )
