"""M07 测试中心 API（Day 14，ADR-030）。

路由挂在 `/projects/{project_id}/tests` 下；团队由 `X-Team-Id` 决定，项目归属
在 service 层校验 —— 跨团队一律 404，不泄漏「项目是否存在」。
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_principal
from app.core.db import get_session
from app.core.principal import Principal

from ..schemas.test import TestRunListOut, TestRunOut, TestSummaryOut
from ..service import test_service

router = APIRouter(tags=["m07-tests"])


@router.post(
    "/projects/{project_id}/tests/run",
    response_model=TestRunOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="在项目工作区运行测试",
)
async def start_test_run(
    project_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> TestRunOut:
    return await test_service.start_run(session, principal, project_id)


@router.get(
    "/projects/{project_id}/tests/runs",
    response_model=TestRunListOut,
    summary="项目测试运行历史",
)
async def list_test_runs(
    project_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> TestRunListOut:
    return await test_service.list_runs(session, principal, project_id, limit=limit)


@router.get(
    "/projects/{project_id}/tests/summary",
    response_model=TestSummaryOut,
    summary="项目测试通过率与趋势",
)
async def test_summary(
    project_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> TestSummaryOut:
    return await test_service.summary(session, principal, project_id, limit=limit)


@router.get(
    "/tests/runs/{run_id}",
    response_model=TestRunOut,
    summary="测试运行详情（含用例）",
)
async def get_test_run(
    run_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
) -> TestRunOut:
    return await test_service.get_run(session, principal, run_id)
