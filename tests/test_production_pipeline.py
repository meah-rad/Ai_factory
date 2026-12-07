"""M12 完整生产流水线的纯函数单测（Day 19）。

不改数据库、不调模型：只守住 PRD 解析、任务归一与开发提示词拼装，
这些地方出错会让整条流水线在第一步就跑偏。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.modules.m12_production.models.production import PRODUCTION_STAGES
from app.modules.m12_production.service.production_service import (
    _development_requirement,
    _extract_json,
    _normalize_tasks,
)


def test_stages_are_ordered_and_complete() -> None:
    assert PRODUCTION_STAGES == (
        "requirement",
        "prd",
        "tasks",
        "develop",
        "test",
        "build",
        "deploy",
        "verify",
    )


@pytest.mark.parametrize(
    "text",
    [
        '{"summary": "ok"}',
        '```json\n{"summary": "ok"}\n```',
        '前缀 {"summary": "ok"} 后缀',
    ],
)
def test_extract_json_accepts_fences_and_noise(text: str) -> None:
    assert _extract_json(text) == {"summary": "ok"}


@pytest.mark.parametrize("text", ["", "not json", "[1, 2]", "{broken"])
def test_extract_json_returns_none_on_garbage(text: str) -> None:
    assert _extract_json(text) is None


def test_normalize_tasks_keeps_structured_items_and_caps_at_eight() -> None:
    prd = {
        "tasks": [
            {"title": f"任务 {i}", "detail": "细节", "acceptance": "完成"}
            for i in range(12)
        ]
    }
    tasks = _normalize_tasks(prd, "原始需求")
    assert len(tasks) == 8
    assert tasks[0]["title"] == "任务 0"
    assert tasks[0]["acceptance"] == "完成"


def test_normalize_tasks_accepts_strings() -> None:
    tasks = _normalize_tasks({"tasks": ["做页面", "加测试"]}, "原始需求")
    assert [item["title"] for item in tasks] == ["做页面", "加测试"]


def test_normalize_tasks_falls_back_to_requirement() -> None:
    tasks = _normalize_tasks({}, "做一个待办清单")
    assert len(tasks) == 1
    assert "待办清单" in tasks[0]["detail"]


def test_development_requirement_contains_prd_and_acceptance() -> None:
    run = SimpleNamespace(requirement_text="做一个待办清单")
    prd = {
        "summary": "团队待办",
        "acceptance": ["能添加", "能完成"],
        "tasks": [{"title": "列表页", "detail": "渲染列表", "acceptance": "可见"}],
    }
    text = _development_requirement(run, prd)
    assert "做一个待办清单" in text
    assert "团队待办" in text
    assert "能添加" in text
    assert "列表页" in text
    assert "渲染列表" in text


def test_development_requirement_is_bounded() -> None:
    run = SimpleNamespace(requirement_text="x" * 50_000)
    text = _development_requirement(run, {"summary": "s"})
    assert len(text) <= 20_000
