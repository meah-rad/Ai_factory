"""M11 使用分析的接口模型（Day 17）。"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

Range = str


class UsagePointOut(BaseModel):
    day: date
    pv: int = 0
    uv: int = 0
    sessions: int = 0
    errors_5xx: int = 0
    p95_ms: int = 0
    bytes_out: int = 0
    score: int | None = None
    grade: str | None = None


class UsageSummaryOut(BaseModel):
    project_id: uuid.UUID
    range: str
    pv: int = 0
    uv: int = 0
    sessions: int = 0
    errors_5xx: int = 0
    error_rate: float = 0.0
    p95_ms: int = 0
    bytes_out: int = 0
    score: int | None = None
    grade: str | None = None
    has_data: bool = False
    points: list[UsagePointOut] = Field(default_factory=list)


class AppUsageOut(BaseModel):
    project_id: uuid.UUID
    project_name: str
    slug: str
    pv: int = 0
    uv: int = 0
    sessions: int = 0
    errors_5xx: int = 0
    p95_ms: int = 0
    uv_prev_week: int = 0
    wow_pct: float | None = None
    score: int | None = None
    grade: str | None = None


class TeamUsageOut(BaseModel):
    range: str
    apps: list[AppUsageOut] = Field(default_factory=list)
    total_pv: int = 0
    total_uv: int = 0
    total_errors: int = 0
    generated_at: datetime


class ModelCostOut(BaseModel):
    model: str
    requests: int = 0
    total_tokens: int = 0
    cost_usd: float = 0.0


class ProjectCostViewOut(BaseModel):
    """项目成本 vs 使用量：给 Day 24 的“值不值得继续做”提供右半边数据。"""

    project_id: uuid.UUID
    range: str
    pv: int = 0
    uv: int = 0
    sessions: int = 0
    ai_cost_usd: float = 0.0
    cost_per_uv_usd: float | None = None
    total_tokens: int = 0
    requests: int = 0
    errors: int = 0
    by_model: list[ModelCostOut] = Field(default_factory=list)
    has_data: bool = False


class ScorecardOut(BaseModel):
    """viewer 也能看的最小评分卡：只给分数与等级，不给流量明细。"""

    project_id: uuid.UUID
    score: int | None = None
    grade: str | None = None
    day: date | None = None
    computed_at: datetime | None = None


class IngestResultOut(BaseModel):
    events: int
    skipped: int
    offset: int
    log_path: str


class ScoreFactorOut(BaseModel):
    key: str
    label: str
    score: int
    max_score: int
    detail: str


class SuggestionOut(BaseModel):
    action: str
    reason: str


class AppOverviewOut(BaseModel):
    project_id: uuid.UUID
    project_name: str
    slug: str
    pv: int = 0
    uv: int = 0
    sessions: int = 0
    errors_5xx: int = 0
    error_rate: float = 0.0
    p95_ms: int = 0
    bytes_out: int = 0
    cpu_pct: float | None = None
    mem_mb: float | None = None
    ai_cost_usd: float = 0.0
    ai_tokens: int = 0
    ai_requests: int = 0
    cost_per_uv_usd: float | None = None
    score: int = 0
    grade: str = "D"
    factors: list[ScoreFactorOut] = Field(default_factory=list)
    suggestion: SuggestionOut | None = None


class OverviewOut(BaseModel):
    range: str
    apps: list[AppOverviewOut] = Field(default_factory=list)
    total_pv: int = 0
    total_uv: int = 0
    total_errors: int = 0
    total_cost_usd: float = 0.0
    generated_at: datetime


class BackfillIn(BaseModel):
    days: int = Field(default=7, ge=1, le=90)


class BackfillOut(BaseModel):
    days: int
    rows: int
    from_day: date
    to_day: date


class RetentionIn(BaseModel):
    days: int | None = Field(default=None, ge=1, le=365)


class RetentionOut(BaseModel):
    days: int
    removed: int
    cutoff: datetime
