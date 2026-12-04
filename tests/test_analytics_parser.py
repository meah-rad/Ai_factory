"""M11 access.log 解析与评分（纯函数，Day 17）。"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from app.modules.m11_analytics.service.analytics_parser import (
    grade_for,
    parse_access_line,
    score_for,
)


def _line(**overrides) -> str:
    payload = {
        "StartUTC": "2026-12-04T08:00:00.123456789Z",
        "RouterName": "aif-app-demo-v1",
        "RequestMethod": "GET",
        "RequestPath": "/api/customers?page=1",
        "OriginStatus": 200,
        "Duration": 12_500_000,
        "DownstreamContentSize": 2048,
        "ClientHost": "10.1.2.3",
        "request_User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/131.0",
        "request_Referer": "https://apps.localhost/",
    }
    payload.update(overrides)
    return json.dumps(payload)


def test_parses_valid_line() -> None:
    visit = parse_access_line(_line(), salt="salt")
    assert visit is not None
    assert visit.router == "aif-app-demo-v1"
    assert visit.method == "GET"
    assert visit.path == "/api/customers?page=1"
    assert visit.status == 200
    assert visit.duration_ms == 12
    assert visit.bytes_out == 2048
    assert visit.ua_family == "chrome"
    assert visit.referer_host == "apps.localhost"
    assert len(visit.ip_hash) == 32
    assert len(visit.session_id) == 16
    assert visit.ts == datetime(2026, 12, 4, 8, 0, 0, 123456, tzinfo=UTC)


def test_hash_is_stable_and_salted() -> None:
    first = parse_access_line(_line(), salt="a")
    second = parse_access_line(_line(), salt="a")
    other = parse_access_line(_line(), salt="b")
    assert first is not None and second is not None and other is not None
    assert first.ip_hash == second.ip_hash
    assert first.ip_hash != other.ip_hash


def test_falls_back_to_downstream_status() -> None:
    visit = parse_access_line(_line(OriginStatus=None, DownstreamStatus=502), salt="s")
    assert visit is not None
    assert visit.status == 502


def test_rejects_non_json_and_missing_router() -> None:
    assert parse_access_line("GET / 200", salt="s") is None
    assert parse_access_line("", salt="s") is None
    assert parse_access_line(_line(RouterName=""), salt="s") is None
    assert parse_access_line(_line(StartUTC=""), salt="s") is None


def test_ua_families() -> None:
    cases = {
        "Mozilla/5.0 MicroMessenger/8.0": "wechat",
        "Mozilla/5.0 Edg/131.0": "edge",
        "curl/8.5.0": "curl",
        "python-requests/2.31": "bot",
        "": "unknown",
        "SomeCustomAgent/1.0": "other",
    }
    for ua, expected in cases.items():
        visit = parse_access_line(_line(**{"request_User-Agent": ua}), salt="s")
        assert visit is not None
        assert visit.ua_family == expected


def test_duration_nanoseconds_to_ms() -> None:
    visit = parse_access_line(_line(Duration=999_000), salt="s")
    assert visit is not None
    assert visit.duration_ms == 0
    visit = parse_access_line(_line(Duration="1500000000"), salt="s")
    assert visit is not None
    assert visit.duration_ms == 1500


@pytest.mark.parametrize(
    ("score", "grade"), [(100, "A"), (80, "A"), (79, "B"), (60, "B"), (59, "C"), (40, "C"), (39, "D"), (20, "D"), (19, "E")]
)
def test_grade_boundaries(score: int, grade: str) -> None:
    assert grade_for(score) == grade


def test_score_without_visitors_is_zero() -> None:
    score, factors = score_for(pv=0, uv=0, sessions=0, errors=0)
    assert score == 0
    assert factors["uv"] == 0


def test_score_rewards_traffic_and_quality() -> None:
    healthy, factors = score_for(pv=600, uv=60, sessions=120, errors=0)
    assert healthy >= 80
    assert factors["quality_score"] == 20
    broken, _ = score_for(pv=100, uv=10, sessions=10, errors=40)
    assert broken < healthy

def test_strips_traefik_provider_suffix() -> None:
    visit = parse_access_line(_line(RouterName="aif-app-demo-v1@file"), salt="s")
    assert visit is not None
    assert visit.router == "aif-app-demo-v1"
