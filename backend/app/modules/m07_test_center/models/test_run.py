"""M07 测试中心的数据模型。

设计取舍（ADR-030）：

* 不建 `m07_fix_attempts`。Day 12 的开发流水线已经用「test → coder fix → test」
  的循环实现了修复尝试，再建一张表只会出现两套互相不知道的计数器。这里只记录
  **测试本身**（运行 + 用例），修复仍由调用方（开发流水线/人）决定。
* `output` 存原始输出（截断到 200,000 字符），用例结果是**解析后的派生视图**。
  解析器升级后可以重放历史输出，不需要重新跑测试。
* `traceback` 与 `file_path/line_no` 分开存：前端列表只需要「哪个文件第几行」，
  详情页才展开完整堆栈。
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.base import Base, TimestampMixin

TEST_STATUSES = ("pending", "running", "passed", "failed", "error", "cancelled")
CASE_STATUSES = ("passed", "failed", "error", "skipped")
FAILURE_KINDS = (
    "assertion",
    "import",
    "syntax",
    "timeout",
    "environment",
    "runtime",
    "unknown",
)


class TestRun(Base, TimestampMixin):
    """一次测试执行。"""

    __tablename__ = "m07_test_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_teams.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m02_projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    command: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output: Mapped[str] = mapped_column(Text, nullable=False, default="")
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m01_users.id", ondelete="SET NULL"),
        nullable=True,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    cases: Mapped[list[TestCase]] = relationship(
        "TestCase",
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="TestCase.created_at",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'passed', 'failed', 'error', 'cancelled')",
            name="ck_m07_test_runs_status",
        ),
        CheckConstraint("total >= 0", name="ck_m07_test_runs_total_non_negative"),
        CheckConstraint("passed >= 0", name="ck_m07_test_runs_passed_non_negative"),
        CheckConstraint("failed >= 0", name="ck_m07_test_runs_failed_non_negative"),
        CheckConstraint("errors >= 0", name="ck_m07_test_runs_errors_non_negative"),
        Index("ix_m07_test_runs_team_created", "team_id", "created_at"),
        Index("ix_m07_test_runs_project_created", "project_id", "created_at"),
    )


class TestCase(Base):
    """单条用例结果（解析自 `unittest -v` 输出）。"""

    __tablename__ = "m07_test_cases"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("m07_test_runs.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    traceback: Mapped[str] = mapped_column(Text, nullable=False, default="")
    file_path: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    line_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    run: Mapped[TestRun] = relationship("TestRun", back_populates="cases")

    __table_args__ = (
        CheckConstraint(
            "status IN ('passed', 'failed', 'error', 'skipped')",
            name="ck_m07_test_cases_status",
        ),
        CheckConstraint(
            "kind IN ('assertion', 'import', 'syntax', 'timeout', 'environment', "
            "'runtime', 'unknown')",
            name="ck_m07_test_cases_kind",
        ),
        Index("ix_m07_test_cases_run", "run_id"),
        Index("ix_m07_test_cases_kind", "kind"),
    )
