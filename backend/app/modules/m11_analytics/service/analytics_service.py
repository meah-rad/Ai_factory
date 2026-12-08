"""M11 使用分析：access.log 增量采集、日汇总、评分卡与查询（Day 17）。

不引入 Celery：lifespan 里的周期任务足够跑内网单机（ADR-033），
采集位点落 `m11_ingest_cursors`，进程重启后从上次 offset 继续。
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AnalyticsRangeInvalid, ProjectNotFound, TeamRequired
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m02_projects.repo import project_repo
from app.modules.m02_projects.service import project_access
from app.modules.m11_analytics.models.analytics import VisitEvent
from app.modules.m11_analytics.repo import analytics_repo
from app.modules.m04_models.service import provider_service as model_usage_service
from app.modules.m11_analytics.schemas.analytics import (
    AppOverviewOut,
    AppUsageOut,
    BackfillOut,
    IngestResultOut,
    ModelCostOut,
    OverviewOut,
    ProjectCostViewOut,
    RetentionOut,
    ScorecardOut,
    ScoreFactorOut,
    SuggestionOut,
    TeamUsageOut,
    UsagePointOut,
    UsageSummaryOut,
)
from app.modules.m11_analytics.service.analytics_parser import (
    grade_for,
    parse_access_line,
    score_for,
)

logger = logging.getLogger(__name__)

INGEST_SOURCE = "traefik"
MAX_LINES_PER_TICK = 20_000
# 进程内累计量，供 /metrics 暴露解析质量；重启归零，仅作趋势参考。
INGEST_STATS: dict[str, int | str | None] = {
    "parsed": 0,
    "malformed": 0,
    "unmatched": 0,
    "last_ingest_at": None,
}


def ingest_stats() -> dict[str, int | str | None]:
    return dict(INGEST_STATS)
RANGE_DAYS = {"24h": 1, "7d": 7, "30d": 30}


@dataclass(frozen=True, slots=True)
class IngestResult:
    events: int
    skipped: int
    offset: int
    log_path: str


def range_start(range: str) -> datetime:
    days = RANGE_DAYS.get(range)
    if days is None:
        raise AnalyticsRangeInvalid(details={"allowed": sorted(RANGE_DAYS)})
    return datetime.now(UTC) - timedelta(days=days)


def _parse_lines(lines: list[bytes], *, salt: str) -> tuple[list, int]:
    """返回 (解析成功的事件, 无法解析的行数)。路由未匹配的行在调用方另计。"""
    parsed = []
    malformed = 0
    for raw in lines:
        text = raw.decode("utf-8", errors="replace")
        item = parse_access_line(text, salt=salt)
        if item is None:
            malformed += 1
        else:
            parsed.append(item)
    return parsed, malformed


async def ingest_traefik(session: AsyncSession, *, salt: str) -> IngestResult:
    settings = get_settings()
    path = Path(settings.traefik_log_dir) / "access.log"
    cursor = await analytics_repo.get_cursor(session, INGEST_SOURCE)
    if not path.exists():
        return IngestResult(0, 0, cursor.offset if cursor else 0, str(path))

    stat = path.stat()
    offset = 0
    if cursor is not None and cursor.inode == stat.st_ino and stat.st_size >= cursor.offset:
        offset = cursor.offset
    offset = min(offset, stat.st_size)

    lines: list[bytes] = []
    with path.open("rb") as handle:
        handle.seek(offset)
        for _ in range(MAX_LINES_PER_TICK):
            line = handle.readline()
            if not line:
                break
            lines.append(line)
        new_offset = handle.tell()

    parsed, malformed = _parse_lines(lines, salt=salt)
    INGEST_STATS["parsed"] = int(INGEST_STATS["parsed"] or 0) + len(parsed)
    INGEST_STATS["malformed"] = int(INGEST_STATS["malformed"] or 0) + malformed
    INGEST_STATS["last_ingest_at"] = datetime.now(UTC).isoformat()
    if malformed:
        logger.warning(
            "traefik_access_parse_errors",
            extra={"malformed": malformed, "parsed": len(parsed)},
        )
    skipped = malformed
    if not parsed:
        await analytics_repo.upsert_cursor(
            session, source=INGEST_SOURCE, inode=stat.st_ino, offset=new_offset
        )
        await session.commit()
        return IngestResult(0, skipped, new_offset, str(path))

    routers = await analytics_repo.deployment_map(session)
    events: list[VisitEvent] = []
    for item in parsed:
        target = routers.get(item.router)
        if target is None:
            skipped += 1
            continue
        deployment_id, project_id, team_id = target
        events.append(
            VisitEvent(
                team_id=team_id,
                project_id=project_id,
                deployment_id=deployment_id,
                ts=item.ts,
                method=item.method,
                path=item.path,
                status=item.status,
                duration_ms=item.duration_ms,
                bytes_out=item.bytes_out,
                ip_hash=item.ip_hash,
                ua_family=item.ua_family,
                referer_host=item.referer_host,
                session_id=item.session_id,
            )
        )

    unmatched = len(parsed) - len(events)
    if unmatched > 0:
        INGEST_STATS["unmatched"] = int(INGEST_STATS["unmatched"] or 0) + unmatched
    await analytics_repo.add_events(session, events)
    await analytics_repo.upsert_cursor(
        session, source=INGEST_SOURCE, inode=stat.st_ino, offset=new_offset
    )
    await session.commit()
    logger.info(
        "analytics_ingested",
        extra={"events": len(events), "skipped": skipped, "offset": new_offset},
    )
    return IngestResult(len(events), skipped, new_offset, str(path))


async def rollup_day(session: AsyncSession, day) -> int:
    rows = await analytics_repo.day_rows(session, day=day)
    for row in rows:
        score, factors = score_for(
            pv=int(row.pv or 0),
            uv=int(row.uv or 0),
            sessions=int(row.sessions or 0),
            errors=int(row.errors_5xx or 0),
        )
        await analytics_repo.upsert_daily(
            session,
            project_id=row.project_id,
            team_id=row.team_id,
            day=day,
            pv=int(row.pv or 0),
            uv=int(row.uv or 0),
            sessions=int(row.sessions or 0),
            errors_5xx=int(row.errors_5xx or 0),
            p95_ms=int(row.p95_ms or 0),
            bytes_out=int(row.bytes_out or 0),
        )
        await analytics_repo.upsert_scorecard(
            session,
            project_id=row.project_id,
            day=day,
            score=score,
            grade=grade_for(score),
            factors=factors,
        )
    await session.commit()
    return len(rows)


def backfill_window(days: int, today) -> list:
    """返回需要补算的日期，从 today-days+1 到 today。"""
    return [today - timedelta(days=offset) for offset in range(days - 1, -1, -1)]


async def backfill(
    principal: Principal, session: AsyncSession, *, days: int = 7
) -> BackfillOut:
    """按区间补算漏跑的 rollup_daily / score_apps；team:manage 才能触发。"""
    if principal.active_team_id is None:
        raise TeamRequired()
    require_permission(principal, "team:manage", team_id=principal.active_team_id)
    window = backfill_window(days, datetime.now(UTC).date())
    total = 0
    for day in window:
        total += await rollup_day(session, day)
    logger.info("analytics_backfill", extra={"days": days, "rows": total})
    return BackfillOut(
        days=days,
        rows=total,
        from_day=window[0],
        to_day=window[-1],
    )


async def backfill_missed(days: int) -> int:
    """启动时补算最近 days 天，覆盖进程停机期间漏跑的汇总。"""
    if days <= 0:
        return 0
    total = 0
    from app.core.db import get_session_factory

    factory = get_session_factory()
    async with factory() as session:
        for day in backfill_window(days, datetime.now(UTC).date()):
            total += await rollup_day(session, day)
    if total:
        logger.info("analytics_startup_backfill", extra={"days": days, "rows": total})
    return total


async def purge_retention(
    principal: Principal, session: AsyncSession, *, days: int | None = None
) -> RetentionOut:
    """手动触发访问事件保留清理；配合每日 ingest_loop 的自动清理。"""
    if principal.active_team_id is None:
        raise TeamRequired()
    require_permission(principal, "team:manage", team_id=principal.active_team_id)
    effective = days or get_settings().analytics_event_retention_days
    cutoff = datetime.now(UTC) - timedelta(days=effective)
    removed = await analytics_repo.purge_before(session, cutoff=cutoff)
    await session.commit()
    logger.info("analytics_retention", extra={"days": effective, "removed": removed})
    return RetentionOut(days=effective, removed=removed, cutoff=cutoff)


async def _load_project(session: AsyncSession, principal: Principal, project_id: uuid.UUID):
    if principal.active_team_id is None:
        raise TeamRequired()
    return await project_access.require_project_permission(
        session, principal, project_id, "project:read"
    )


def _points(rows) -> list[UsagePointOut]:
    points: list[UsagePointOut] = []
    for metric, score in rows:
        points.append(
            UsagePointOut(
                day=metric.day,
                pv=metric.pv,
                uv=metric.uv,
                sessions=metric.sessions,
                errors_5xx=metric.errors_5xx,
                p95_ms=metric.p95_ms,
                bytes_out=metric.bytes_out,
                score=score.score if score else None,
                grade=score.grade if score else None,
            )
        )
    return points


async def project_usage(
    principal: Principal,
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    range: str = "7d",
) -> UsageSummaryOut:
    project = await _load_project(session, principal, project_id)
    require_permission(principal, "analytics:read", team_id=project.team_id, scope="detail")
    start = range_start(range)
    stats = await analytics_repo.range_stats(
        session, project_id=project.id, team_id=project.team_id, start=start
    )
    rows = await analytics_repo.daily_rows(
        session, project_id=project.id, start_day=start.date()
    )
    latest = await analytics_repo.latest_scorecard(session, project_id=project.id)
    pv = stats["pv"]
    has_data = pv > 0 or bool(rows)
    return UsageSummaryOut(
        project_id=project.id,
        range=range,
        pv=pv,
        uv=stats["uv"],
        sessions=stats["sessions"],
        errors_5xx=stats["errors_5xx"],
        error_rate=round(stats["errors_5xx"] / pv, 4) if pv else 0.0,
        p95_ms=stats["p95_ms"],
        bytes_out=stats["bytes_out"],
        score=latest.score if latest and has_data else None,
        grade=latest.grade if latest and has_data else None,
        has_data=has_data,
        points=_points(rows),
    )


async def project_cost_view(
    principal: Principal,
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    range: str = "7d",
) -> ProjectCostViewOut:
    """成本 vs 使用量：AI 成本来自 M04 流水，PV/UV 来自 M11 汇总。

    只给所有者/管理员看逐模型拆分；viewer 仍可读 project:read，但这里要求
    analytics:read 的 detail 范围 —— 与项目用量页保持同一门槛。
    """
    project = await _load_project(session, principal, project_id)
    require_permission(principal, "analytics:read", team_id=project.team_id, scope="detail")
    days = RANGE_DAYS.get(range)
    if days is None:
        raise AnalyticsRangeInvalid(details={"allowed": sorted(RANGE_DAYS)})
    start = range_start(range)
    stats = await analytics_repo.range_stats(
        session, project_id=project.id, team_id=project.team_id, start=start
    )
    cost = await model_usage_service.project_cost(
        team_id=project.team_id, project_id=project.id, since_hours=days * 24
    )
    uv = int(stats["uv"])
    ai_cost = float(cost["cost_usd"])
    return ProjectCostViewOut(
        project_id=project.id,
        range=range,
        pv=int(stats["pv"]),
        uv=uv,
        sessions=int(stats["sessions"]),
        ai_cost_usd=ai_cost,
        cost_per_uv_usd=round(ai_cost / uv, 6) if uv else None,
        total_tokens=int(cost["total_tokens"]),
        requests=int(cost["requests"]),
        errors=int(cost["errors"]),
        by_model=[ModelCostOut(**item) for item in cost["by_model"]],
        has_data=ai_cost > 0 or int(stats["pv"]) > 0,
    )


async def team_usage(
    principal: Principal, session: AsyncSession, *, range: str = "7d"
) -> TeamUsageOut:
    if principal.active_team_id is None:
        raise TeamRequired()
    require_permission(principal, "analytics:read", team_id=principal.active_team_id, scope="summary")
    start = range_start(range)
    rows = await analytics_repo.team_stats(
        session, team_id=principal.active_team_id, start=start
    )
    now = datetime.now(UTC)
    period = now - start
    prev_rows = await analytics_repo.team_stats(
        session,
        team_id=principal.active_team_id,
        start=start - period,
        end=start,
    )
    prev_uv = {row.project_id: int(row.uv or 0) for row in prev_rows}
    apps: list[AppUsageOut] = []
    for row in rows:
        score, _ = score_for(
            pv=int(row.pv or 0),
            uv=int(row.uv or 0),
            sessions=int(row.sessions or 0),
            errors=int(row.errors_5xx or 0),
        )
        apps.append(
            AppUsageOut(
                project_id=row.project_id,
                project_name=row.name,
                slug=row.slug,
                pv=int(row.pv or 0),
                uv=int(row.uv or 0),
                sessions=int(row.sessions or 0),
                errors_5xx=int(row.errors_5xx or 0),
                p95_ms=int(row.p95_ms or 0),
                uv_prev_week=prev_uv.get(row.project_id, 0),
                wow_pct=(
                    round(
                        (int(row.uv or 0) - prev_uv.get(row.project_id, 0))
                        * 100
                        / prev_uv[row.project_id],
                        1,
                    )
                    if prev_uv.get(row.project_id)
                    else None
                ),
                score=score,
                grade=grade_for(score),
            )
        )
    return TeamUsageOut(
        range=range,
        apps=apps,
        total_pv=sum(app.pv for app in apps),
        total_uv=sum(app.uv for app in apps),
        total_errors=sum(app.errors_5xx for app in apps),
        generated_at=datetime.now(UTC),
    )


def _factor_list(factors: dict) -> list[ScoreFactorOut]:
    return [
        ScoreFactorOut(
            key="uv",
            label="触达（UV）",
            score=int(factors.get("uv_score", 0)),
            max_score=40,
            detail=f"活跃用户 {factors.get('uv', 0)}",
        ),
        ScoreFactorOut(
            key="depth",
            label="深度（PV/UV）",
            score=int(factors.get("depth_score", 0)),
            max_score=30,
            detail=(
                f"{round(int(factors.get('pv', 0)) / max(int(factors.get('uv', 0)), 1), 2)} 页/人"
            ),
        ),
        ScoreFactorOut(
            key="quality",
            label="质量（错误率）",
            score=int(factors.get("quality_score", 0)),
            max_score=20,
            detail=(
                f"{round(int(factors.get('errors', 0)) / max(int(factors.get('pv', 0)), 1) * 100, 2)}% 5xx"
            ),
        ),
        ScoreFactorOut(
            key="return",
            label="回访（会话/UV）",
            score=int(factors.get("return_score", 0)),
            max_score=10,
            detail=(
                f"{round(int(factors.get('sessions', 0)) / max(int(factors.get('uv', 0)), 1), 2)} 会话/人"
            ),
        ),
    ]


def _suggestion(score: int, grade: str, factors: dict) -> SuggestionOut:
    if grade == "A":
        return SuggestionOut(action="保持投入", reason="用户规模与深度都在健康区间。")
    if grade == "B":
        if factors.get("return_score", 0) < 10:
            return SuggestionOut(action="提升回访", reason="有用户但没有形成重复使用。")
        return SuggestionOut(action="加深使用", reason="触达不错，PV/UV 深度还有空间。")
    if grade == "C":
        if factors.get("quality_score", 0) < 20:
            return SuggestionOut(action="先修错误", reason="5xx 比例拖累了评分，先降错误率。")
        return SuggestionOut(action="扩大触达", reason="质量尚可，但使用人数偏少。")
    return SuggestionOut(action="评估收缩", reason="流量与深度都很低，考虑归档或重做需求。")


async def overview(
    principal: Principal, session: AsyncSession, *, range: str = "7d"
) -> OverviewOut:
    """团队运营看板：每个应用的流量、资源、成本、因子与建议。"""
    if principal.active_team_id is None:
        raise TeamRequired()
    if range not in RANGE_DAYS:
        raise AnalyticsRangeInvalid(details={"allowed": sorted(RANGE_DAYS)})
    require_permission(
        principal, "analytics:read", team_id=principal.active_team_id, scope="summary"
    )
    start = range_start(range)
    rows = await analytics_repo.team_stats(
        session, team_id=principal.active_team_id, start=start
    )
    stats = {row.project_id: row for row in rows}
    role = principal.role_in(principal.active_team_id)
    visible_to = None if role in ("owner", "admin") else principal.user_id
    projects = await project_repo.list_for_team(
        session,
        team_id=principal.active_team_id,
        visible_to_user_id=visible_to,
    )
    resources = await analytics_repo.latest_project_resources(
        session, team_id=principal.active_team_id
    )
    costs = await model_usage_service.team_cost_by_project(
        team_id=principal.active_team_id, since_hours=RANGE_DAYS[range] * 24
    )

    apps: list[AppOverviewOut] = []
    for project in projects:
        row = stats.get(project.id)
        pv = int(row.pv or 0) if row else 0
        uv = int(row.uv or 0) if row else 0
        sessions = int(row.sessions or 0) if row else 0
        errors = int(row.errors_5xx or 0) if row else 0
        p95 = int(row.p95_ms or 0) if row else 0
        bytes_out = int(row.bytes_out or 0) if row else 0
        score, factors = score_for(pv=pv, uv=uv, sessions=sessions, errors=errors)
        grade = grade_for(score)
        cost = costs.get(project.id, {})
        ai_cost = float(cost.get("cost_usd", 0.0))
        cpu, mem = resources.get(project.id, (None, None))
        apps.append(
            AppOverviewOut(
                project_id=project.id,
                project_name=project.name,
                slug=project.slug,
                pv=pv,
                uv=uv,
                sessions=sessions,
                errors_5xx=errors,
                error_rate=round(errors / pv, 4) if pv else 0.0,
                p95_ms=p95,
                bytes_out=bytes_out,
                cpu_pct=cpu,
                mem_mb=mem,
                ai_cost_usd=ai_cost,
                ai_tokens=int(cost.get("total_tokens", 0)),
                ai_requests=int(cost.get("requests", 0)),
                cost_per_uv_usd=round(ai_cost / uv, 6) if uv else None,
                score=score,
                grade=grade,
                factors=_factor_list(factors) if uv else [],
                suggestion=_suggestion(score, grade, factors) if uv else None,
            )
        )
    apps.sort(key=lambda app: (app.score, app.uv), reverse=True)
    return OverviewOut(
        range=range,
        apps=apps,
        total_pv=sum(app.pv for app in apps),
        total_uv=sum(app.uv for app in apps),
        total_errors=sum(app.errors_5xx for app in apps),
        total_cost_usd=round(sum(app.ai_cost_usd for app in apps), 6),
        generated_at=datetime.now(UTC),
    )


async def scorecard(
    principal: Principal, session: AsyncSession, project_id: uuid.UUID
) -> ScorecardOut:
    """viewer 可见的最小评分卡：只有分数/等级，不含流量明细（ADR-016）。"""
    project = await _load_project(session, principal, project_id)
    require_permission(
        principal, "analytics:read", team_id=project.team_id, scope="summary"
    )
    latest = await analytics_repo.latest_scorecard(session, project_id=project.id)
    if latest is None:
        return ScorecardOut(project_id=project.id)
    return ScorecardOut(
        project_id=project.id,
        score=latest.score,
        grade=latest.grade,
        day=latest.day,
        computed_at=latest.computed_at,
    )


async def export_usage_csv(
    principal: Principal,
    session: AsyncSession,
    project_id: uuid.UUID,
    *,
    range: str = "7d",
) -> str:
    """导出日粒度 CSV（owner/admin）。不含 ip_hash/session_id 等可识别字段。"""
    project = await _load_project(session, principal, project_id)
    require_permission(
        principal, "analytics:export", team_id=project.team_id, scope="detail"
    )
    if range not in RANGE_DAYS:
        raise AnalyticsRangeInvalid()
    start = range_start(range)
    rows = await analytics_repo.daily_rows(
        session, project_id=project.id, start_day=start.date()
    )
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["day", "pv", "uv", "sessions", "errors_5xx", "p95_ms", "bytes_out", "score", "grade"]
    )
    for metric, score_row in rows:
        writer.writerow(
            [
                metric.day.isoformat(),
                metric.pv,
                metric.uv,
                metric.sessions,
                metric.errors_5xx,
                metric.p95_ms,
                metric.bytes_out,
                score_row.score if score_row else "",
                score_row.grade if score_row else "",
            ]
        )
    logger.info(
        "analytics_exported",
        extra={"project_id": str(project.id), "range": range, "rows": len(rows)},
    )
    return buffer.getvalue()


async def ingest_now(principal: Principal, session: AsyncSession) -> IngestResultOut:
    if principal.active_team_id is None:
        raise TeamRequired()
    require_permission(principal, "team:manage", team_id=principal.active_team_id)
    settings = get_settings()
    result = await ingest_traefik(session, salt=settings.secret_key)
    await rollup_day(session, datetime.now(UTC).date())
    return IngestResultOut(
        events=result.events,
        skipped=result.skipped,
        offset=result.offset,
        log_path=result.log_path,
    )


async def ingest_loop() -> None:
    """周期采集 + 日汇总 + 过期清理；异常只记日志，不终止循环。"""
    from app.core.db import get_session_factory

    settings = get_settings()
    factory = get_session_factory()
    while True:
        try:
            today = datetime.now(UTC).date()
            async with factory() as session:
                result = await ingest_traefik(session, salt=settings.secret_key)
                if result.events:
                    await rollup_day(session, today)
                cutoff = datetime.now(UTC) - timedelta(days=settings.analytics_event_retention_days)
                removed = await analytics_repo.purge_before(session, cutoff=cutoff)
                await session.commit()
                if removed:
                    logger.info("analytics_purged", extra={"events": removed})
        except asyncio.CancelledError:  # pragma: no cover - 正常停机路径
            raise
        except Exception:  # noqa: BLE001 - 采集失败不应拖垮服务
            logger.exception("analytics_ingest_failed")
        await asyncio.sleep(settings.analytics_ingest_interval_seconds)
