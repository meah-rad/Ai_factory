"""M07 接口模型。"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class TestCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    status: str
    duration_ms: int | None = None
    message: str
    traceback: str
    file_path: str
    line_no: int | None = None
    kind: str


class TestRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    team_id: uuid.UUID
    project_id: uuid.UUID
    status: str
    command: str
    total: int
    passed: int
    failed: int
    errors: int
    skipped: int
    duration_ms: int
    exit_code: int | None = None
    output: str
    error_code: str | None = None
    created_by: uuid.UUID | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    cases: list[TestCaseOut] = Field(default_factory=list)


class TestRunListOut(BaseModel):
    items: list[TestRunOut]


class TestTrendPoint(BaseModel):
    created_at: datetime
    status: str
    total: int
    passed: int


class TestSummaryOut(BaseModel):
    total_runs: int
    last_status: str | None = None
    last_run_at: datetime | None = None
    pass_rate: float
    cases_total: int
    cases_passed: int
    trend: list[TestTrendPoint] = Field(default_factory=list)
