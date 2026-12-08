"""Prometheus 文本指标（Day 21）。

只暴露“实时资源 + 近 24h 模型消耗”，不暴露 API Key、项目 slug 以外的敏感信息。
没有引入 prometheus_client：指标量很小，手写文本格式少一个依赖、也更容易在
测试里断言（不启动 HTTP 客户端）。
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.m04_models.service import provider_service
from app.modules.m09_runtime.repo import runtime_repo


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _labels(**items: str) -> str:
    if not items:
        return ""
    body = ",".join(f'{key}="{_escape(value)}"' for key, value in sorted(items.items()))
    return "{" + body + "}"


def _sample(name: str, labels: dict[str, str], value: float) -> str:
    return f"{name}{_labels(**labels)} {value:g}"


async def container_metrics(session: AsyncSession) -> list[str]:
    """每个在跑部署一行 CPU/内存；以最新采样为准，没有采样就记 0。"""
    lines: list[str] = [
        "# HELP aif_containers_live 当前 status=deployed 的应用容器数",
        "# TYPE aif_containers_live gauge",
    ]
    deployments = await runtime_repo.all_live_deployments(session)
    lines.append(f"aif_containers_live {len(deployments)}")
    lines.extend(
        [
            "# HELP aif_container_cpu_percent 应用容器 CPU 使用率（最新采样）",
            "# TYPE aif_container_cpu_percent gauge",
            "# HELP aif_container_memory_mb 应用容器内存占用 MB（最新采样）",
            "# TYPE aif_container_memory_mb gauge",
        ]
    )
    for deployment in deployments:
        stat = await runtime_repo.latest_stat(session, deployment_id=deployment.id)
        labels = {
            "container": deployment.container_name,
            "project": str(deployment.project_id),
            "team": str(deployment.team_id),
        }
        lines.append(_sample("aif_container_cpu_percent", labels, stat.cpu_pct if stat else 0.0))
        lines.append(
            _sample("aif_container_memory_mb", labels, stat.mem_mb if stat else 0.0)
        )
    return lines


async def model_metrics() -> list[str]:
    rows = await provider_service.metrics_by_model(hours=24)
    lines: list[str] = [
        "# HELP aif_model_requests_total_24h 近 24h 模型调用次数（含失败）",
        "# TYPE aif_model_requests_total_24h gauge",
        "# HELP aif_model_tokens_total_24h 近 24h 模型 token 数",
        "# TYPE aif_model_tokens_total_24h gauge",
        "# HELP aif_model_cost_usd_total_24h 近 24h 估算成本（美元）",
        "# TYPE aif_model_cost_usd_total_24h gauge",
    ]
    for row in rows:
        labels = {"model": row["model"]}
        lines.append(_sample("aif_model_requests_total_24h", labels, row["requests"]))
        lines.append(_sample("aif_model_tokens_total_24h", labels, row["total_tokens"]))
        lines.append(
            _sample("aif_model_cost_usd_total_24h", labels, row["cost_usd"])
        )
    return lines


def traefik_log_metrics(log_dir: Path, *, alert_bytes: int) -> list[str]:
    """Traefik access.log 体积与告警位（只读挂载，轮转由宿主脚本负责）。"""
    path = Path(log_dir) / "access.log"
    try:
        exists = path.exists()
        size = path.stat().st_size if exists else 0
        present = 1 if exists else 0
    except OSError:
        size = 0
        present = 0
    return [
        "# HELP aif_traefik_access_log_bytes Traefik access.log 当前字节数",
        "# TYPE aif_traefik_access_log_bytes gauge",
        f"aif_traefik_access_log_bytes {size}",
        "# HELP aif_traefik_access_log_present access.log 是否存在",
        "# TYPE aif_traefik_access_log_present gauge",
        f"aif_traefik_access_log_present {present}",
        "# HELP aif_traefik_access_log_alert 日志是否超过告警阈值",
        "# TYPE aif_traefik_access_log_alert gauge",
        f"aif_traefik_access_log_alert {1 if size >= alert_bytes else 0}",
    ]
