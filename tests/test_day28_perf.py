"""Day 28 性能/日志保留相关纯函数测试。"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.modules.m09_runtime.service.metrics_service import traefik_log_metrics
from app.modules.m11_analytics.schemas.analytics import RetentionIn, RetentionOut
from app.modules.m11_analytics.service.analytics_service import (
    _parse_lines,
    ingest_stats,
)


def test_parse_lines_counts_malformed_lines() -> None:
    parsed, malformed = _parse_lines([b"not-json\n", b"{}\n"], salt="s")
    assert parsed == []
    assert malformed == 2


def test_ingest_stats_is_a_copy() -> None:
    stats = ingest_stats()
    stats["parsed"] = 999
    assert ingest_stats()["parsed"] != 999


def test_traefik_log_metrics_missing_file(tmp_path: Path) -> None:
    lines = traefik_log_metrics(tmp_path, alert_bytes=1_000_000)
    assert "aif_traefik_access_log_bytes 0" in lines
    assert "aif_traefik_access_log_present 0" in lines
    assert "aif_traefik_access_log_alert 0" in lines


def test_traefik_log_metrics_alert_threshold(tmp_path: Path) -> None:
    (tmp_path / "access.log").write_bytes(b"x" * 64)
    lines = traefik_log_metrics(tmp_path, alert_bytes=50)
    assert "aif_traefik_access_log_bytes 64" in lines
    assert "aif_traefik_access_log_present 1" in lines
    assert "aif_traefik_access_log_alert 1" in lines


def test_retention_days_optional_and_bounded() -> None:
    assert RetentionIn().days is None
    assert RetentionIn(days=30).days == 30
    with pytest.raises(ValidationError):
        RetentionIn(days=0)
    with pytest.raises(ValidationError):
        RetentionIn(days=366)


def test_retention_out_shape() -> None:
    from datetime import UTC, datetime

    row = RetentionOut(days=30, removed=2, cutoff=datetime(2026, 1, 1, tzinfo=UTC))
    assert row.removed == 2 and row.days == 30
