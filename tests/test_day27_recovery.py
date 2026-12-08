"""Day 27 恢复与重试的纯函数测试。"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.modules.m09_runtime.service.runtime_service import should_auto_restart
from app.modules.m11_analytics.schemas.analytics import BackfillIn
from app.modules.m11_analytics.service.analytics_service import backfill_window


def test_auto_restart_when_container_exited() -> None:
    assert should_auto_restart(
        deployment_status="deployed",
        container_exists=True,
        container_status="exited",
        last_attempt=None,
        now=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_no_restart_while_running() -> None:
    assert not should_auto_restart(
        deployment_status="deployed",
        container_exists=True,
        container_status="running",
        last_attempt=None,
        now=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_no_restart_for_stopped_deployment() -> None:
    assert not should_auto_restart(
        deployment_status="stopped",
        container_exists=True,
        container_status="exited",
        last_attempt=None,
        now=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_no_restart_inside_cooldown() -> None:
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    assert not should_auto_restart(
        deployment_status="deployed",
        container_exists=True,
        container_status="exited",
        last_attempt=now - timedelta(seconds=60),
        now=now,
    )


def test_backfill_window_is_inclusive_and_ordered() -> None:
    today = date(2026, 3, 5)
    days = backfill_window(3, today)
    assert days == [date(2026, 3, 3), date(2026, 3, 4), date(2026, 3, 5)]


@pytest.mark.parametrize("days", [1, 7, 90])
def test_backfill_payload_accepts_range(days: int) -> None:
    assert BackfillIn(days=days).days == days


@pytest.mark.parametrize("days", [0, 91])
def test_backfill_payload_rejects_out_of_range(days: int) -> None:
    with pytest.raises(ValidationError):
        BackfillIn(days=days)
