"""Prometheus 抓取入口（Day 21）。

放在根路径 `/metrics`，不挂在 `/api/v1` 下：Prometheus 的默认约定就是根路径，
且这里的指标不含用户数据，只有容器资源与按模型的聚合消耗。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session
from app.modules.m09_runtime.service import metrics_service
from app.modules.m11_analytics.service import analytics_service

router = APIRouter()


@router.get("/metrics", response_class=PlainTextResponse, include_in_schema=False)
async def metrics(session: AsyncSession = Depends(get_session)) -> Response:
    settings = get_settings()
    if not settings.metrics_enabled:
        return PlainTextResponse("metrics disabled\n", status_code=404)
    lines = await metrics_service.container_metrics(session)
    lines.extend(await metrics_service.model_metrics())
    lines.extend(
        metrics_service.traefik_log_metrics(
            settings.traefik_log_dir, alert_bytes=settings.traefik_log_alert_bytes
        )
    )
    stats = analytics_service.ingest_stats()
    lines.extend(
        [
            "# HELP aif_traefik_parsed_lines 进程启动以来成功解析的访问日志行数",
            "# TYPE aif_traefik_parsed_lines gauge",
            f"aif_traefik_parsed_lines {stats['parsed']}",
            "# HELP aif_traefik_malformed_lines 进程启动以来无法解析的访问日志行数",
            "# TYPE aif_traefik_malformed_lines gauge",
            f"aif_traefik_malformed_lines {stats['malformed']}",
            "# HELP aif_traefik_unmatched_lines 进程启动以来路由未匹配的访问日志行数",
            "# TYPE aif_traefik_unmatched_lines gauge",
            f"aif_traefik_unmatched_lines {stats['unmatched']}",
        ]
    )
    lines.append("# EOF")
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
