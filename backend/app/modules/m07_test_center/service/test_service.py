"""M07 测试中心服务：在沙箱里跑测试、解析结果、给失败归因。

与 Day 12 开发流水线的区别：流水线只关心「这次开发有没有通过」，用完即弃；
测试中心关心**历史**——每次运行留档、用例可追溯、失败能定位到文件行号，
给后续的修复入口（人改或 Coder 改）提供稳定输入。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session_factory, transaction
from app.core.errors import AppError, ProjectArchived, TestRunNotFound, WorkspaceFileNotFound
from app.core.rbac import Principal, require_permission
from app.core.sandbox_client import run_command
from app.modules.m01_users.repo import team_repo
from app.modules.m02_projects.repo import project_repo
from app.modules.m06_workspace.service.workspace_service import workspace_root_dir

from ..repo import test_repo
from ..schemas.test import (
    TestCaseOut,
    TestRunListOut,
    TestRunOut,
    TestSummaryOut,
    TestTrendPoint,
)
from .test_parser import ParsedRun, failure_summary, parse_test_output

logger = logging.getLogger(__name__)

TEST_COMMAND = ["python", "-m", "unittest", "discover", "-v"]
TEST_COMMAND_TEXT = "python -m unittest discover -v"
MAX_OUTPUT_CHARS = 200_000
TEST_TIMEOUT_SECONDS = 120
#: 同一时间允许跑的测试进程数。测试会写 `__pycache__`，同项目并发没有意义，
#: 不同项目并发则无碍；限 2 是给沙箱留余量。
_MAX_CONCURRENT_RUNS = 2

_semaphore = asyncio.Semaphore(_MAX_CONCURRENT_RUNS)
_tasks: set[asyncio.Task] = set()


async def _load_project(session: AsyncSession, principal: Principal, project_id: uuid.UUID):
    if principal.active_team_id is None:
        from app.core.errors import TeamRequired

        raise TeamRequired()
    project = await project_repo.get(
        session, project_id=project_id, team_id=principal.active_team_id
    )
    if project is None:
        from app.core.errors import ProjectNotFound

        raise ProjectNotFound()
    return project


async def _team_slug(session: AsyncSession, project) -> str:
    team = await team_repo.get(session, project.team_id)
    if team is None:
        from app.core.errors import ProjectNotFound

        raise ProjectNotFound()
    return team.slug


def _run_out(run, *, with_cases: bool = True) -> TestRunOut:
    """显式构造，避免 `model_validate(ORM)` 触发异步 selectin 的 MissingGreenlet。"""
    cases = []
    if with_cases:
        try:
            cases = [TestCaseOut.model_validate(case) for case in run.cases]
        except Exception:  # pragma: no cover - 已 detach 的对象拿不到关系
            cases = []
    return TestRunOut(
        id=run.id,
        team_id=run.team_id,
        project_id=run.project_id,
        status=run.status,
        command=run.command,
        total=run.total,
        passed=run.passed,
        failed=run.failed,
        errors=run.errors,
        skipped=run.skipped,
        duration_ms=run.duration_ms,
        exit_code=run.exit_code,
        output=run.output,
        error_code=run.error_code,
        created_by=run.created_by,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
        cases=cases,
    )


def _decide_status(parsed: ParsedRun, exit_code: int | None) -> str:
    if parsed.total == 0:
        return "error"
    if exit_code == 0 and parsed.failed == 0 and parsed.errors == 0:
        return "passed"
    if parsed.failed or parsed.errors:
        return "failed"
    return "error"


def _case_payloads(parsed: ParsedRun) -> list[dict]:
    return [
        {
            "name": case.name[:300],
            "status": case.status,
            "duration_ms": case.duration_ms,
            "message": case.message,
            "traceback": case.traceback,
            "file_path": case.file_path[:512],
            "line_no": case.line_no,
            "kind": case.kind,
        }
        for case in parsed.cases
    ]


async def start_run(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID
) -> TestRunOut:
    """创建一次 pending 运行并排后台任务。"""
    require_permission(principal, "project:write")
    project = await _load_project(session, principal, project_id)
    if project.status == "archived":
        raise ProjectArchived()
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    if not (root / ".git").is_dir():
        raise WorkspaceFileNotFound("工作区尚未初始化，先初始化工作区再运行测试")

    run = await test_repo.create_run(
        session,
        team_id=project.team_id,
        project_id=project.id,
        status="pending",
        command=TEST_COMMAND_TEXT,
        output="",
        created_by=principal.user_id,
    )
    run_id = run.id
    team_id = project.team_id
    out = _run_out(run, with_cases=False)
    await session.commit()
    schedule(run_id, team_id=team_id, project_id=project_id)
    return out


def schedule(run_id: uuid.UUID, *, team_id: uuid.UUID, project_id: uuid.UUID) -> None:
    task = asyncio.create_task(_run(run_id, team_id=team_id, project_id=project_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _run(run_id: uuid.UUID, *, team_id: uuid.UUID, project_id: uuid.UUID) -> None:
    async with _semaphore:
        factory = get_session_factory()
        try:
            async with factory() as session:
                async with transaction() as tx:
                    project = await project_repo.get(
                        tx, project_id=project_id, team_id=team_id
                    )
                    if project is None:
                        raise TestRunNotFound("项目不存在或已归档")
                    team = await team_repo.get(tx, team_id)
                    if team is None:
                        raise TestRunNotFound("团队不存在")
                    root = workspace_root_dir(team.slug, project.slug)
                    run = await test_repo.get_run(tx, team_id=team_id, run_id=run_id)
                    if run is None:
                        return
                    await test_repo.update_run(
                        tx,
                        run=run,
                        status="running",
                        started_at=datetime.now(timezone.utc),
                    )

                result = await run_command(
                    cwd=str(root),
                    argv=TEST_COMMAND,
                    timeout_seconds=TEST_TIMEOUT_SECONDS,
                )
                combined = "\n".join(part for part in (result.stdout, result.stderr) if part)
                combined = combined[:MAX_OUTPUT_CHARS]
                parsed = parse_test_output(combined, root=str(root))
                status = _decide_status(parsed, result.exit_code)

                async with transaction() as tx:
                    run = await test_repo.get_run(tx, team_id=team_id, run_id=run_id)
                    if run is None:
                        return
                    await test_repo.add_cases(
                        tx, run_id=run_id, cases=_case_payloads(parsed)
                    )
                    await test_repo.update_run(
                        tx,
                        run=run,
                        status=status,
                        total=parsed.total,
                        passed=parsed.passed,
                        failed=parsed.failed,
                        errors=parsed.errors,
                        skipped=parsed.skipped,
                        duration_ms=parsed.duration_ms or result.duration_ms,
                        exit_code=result.exit_code,
                        output=combined,
                        error_code=None if status == "passed" else "TEST_CASES_FAILED",
                        finished_at=datetime.now(timezone.utc),
                    )
        except AppError as exc:
            await _fail(run_id, team_id=team_id, code=exc.code, message=str(exc.message))
        except Exception as exc:  # noqa: BLE001 - 后台任务不能把异常丢掉
            logger.exception("test run %s crashed", run_id)
            await _fail(run_id, team_id=team_id, code="TEST_RUN_CRASHED", message=str(exc)[:500])


async def _fail(
    run_id: uuid.UUID, *, team_id: uuid.UUID, code: str, message: str
) -> None:
    try:
        async with transaction() as tx:
            run = await test_repo.get_run(tx, team_id=team_id, run_id=run_id)
            if run is None:
                return
            await test_repo.update_run(
                tx,
                run=run,
                status="error",
                error_code=code,
                output=(run.output or "") + "\n" + message,
                finished_at=datetime.now(timezone.utc),
            )
    except Exception:  # pragma: no cover - 兜底
        logger.exception("failed to mark test run %s as error", run_id)


async def list_runs(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID, *, limit: int = 20
) -> TestRunListOut:
    require_permission(principal, "project:read")
    project = await _load_project(session, principal, project_id)
    runs = await test_repo.list_for_project(
        session, team_id=project.team_id, project_id=project.id, limit=limit
    )
    return TestRunListOut(items=[_run_out(run) for run in runs])


async def get_run(
    session: AsyncSession, principal: Principal, run_id: uuid.UUID
) -> TestRunOut:
    require_permission(principal, "project:read")
    if principal.active_team_id is None:
        from app.core.errors import TeamRequired

        raise TeamRequired()
    run = await test_repo.get_run(
        session, team_id=principal.active_team_id, run_id=run_id
    )
    if run is None:
        raise TestRunNotFound()
    return _run_out(run)


async def summary(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID, *, limit: int = 20
) -> TestSummaryOut:
    require_permission(principal, "project:read")
    project = await _load_project(session, principal, project_id)
    runs = await test_repo.last_runs(
        session, team_id=project.team_id, project_id=project.id, limit=limit
    )
    total = await test_repo.count_runs(
        session, team_id=project.team_id, project_id=project.id
    )
    cases_total = sum(run.total for run in runs)
    cases_passed = sum(run.passed for run in runs)
    pass_rate = round(cases_passed / cases_total, 4) if cases_total else 0.0
    last = runs[0] if runs else None
    return TestSummaryOut(
        total_runs=total,
        last_status=last.status if last else None,
        last_run_at=last.created_at if last else None,
        pass_rate=pass_rate,
        cases_total=cases_total,
        cases_passed=cases_passed,
        trend=[
            TestTrendPoint(
                created_at=run.created_at,
                status=run.status,
                total=run.total,
                passed=run.passed,
            )
            for run in reversed(runs)
        ],
    )


def summarize(parsed: ParsedRun) -> str:
    return failure_summary(parsed)


__all__ = [
    "failure_summary",
    "get_run",
    "list_runs",
    "schedule",
    "start_run",
    "summarize",
    "summary",
]
