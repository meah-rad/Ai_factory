"""M09 运行监控的纯规则（Day 17）。"""

from __future__ import annotations

from datetime import UTC, datetime

from app.modules.m09_runtime.service.runtime_service import (
    CPU_ALERT_PCT,
    MEM_ALERT_MB,
    evaluate_anomalies,
    parse_log_line,
)


def test_parse_container_timestamp_and_message() -> None:
    ts, message = parse_log_line(
        "2026-12-04T08:00:00.123456789Z [INFO] 服务启动"
    )
    assert message == "[INFO] 服务启动"
    assert ts == datetime(2026, 12, 4, 8, 0, 0, 123456, tzinfo=UTC)


def test_parse_keeps_unparseable_line() -> None:
    ts, message = parse_log_line("这是应用自己的输出，没有时间戳")
    assert ts is None
    assert message == "这是应用自己的输出，没有时间戳"


def test_parse_blank_line() -> None:
    assert parse_log_line("\n") == (None, "")


def test_clean_container_has_no_anomaly() -> None:
    assert (
        evaluate_anomalies(status="running", restart_count=0, cpu_pct=5.0, mem_mb=64.0)
        == []
    )


def test_not_running_is_an_anomaly() -> None:
    assert "container_not_running" in evaluate_anomalies(
        status="exited", restart_count=0, cpu_pct=0.0, mem_mb=0.0
    )


def test_restart_count_is_an_anomaly() -> None:
    assert "container_restarted" in evaluate_anomalies(
        status="running", restart_count=2, cpu_pct=1.0, mem_mb=32.0
    )


def test_thresholds_are_explicit() -> None:
    anomalies = evaluate_anomalies(
        status="running",
        restart_count=0,
        cpu_pct=CPU_ALERT_PCT,
        mem_mb=MEM_ALERT_MB,
    )
    assert anomalies == ["cpu_high", "memory_high"]
