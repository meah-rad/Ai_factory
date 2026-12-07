"""Day 24/25 纯逻辑测试：运营看板建议、开发增量参数、项目 Skill 绑定模型。"""

from __future__ import annotations

import uuid

import pytest

from app.modules.m03_agents.schemas.dev import DevRunCreateIn, DevRunOut
from app.modules.m05_skills.schemas.skill import ProjectSkillIn
from app.modules.m11_analytics.service.analytics_parser import score_for
from app.modules.m11_analytics.service.analytics_service import _factor_list, _suggestion


def test_dev_run_create_defaults_are_non_incremental():
    payload = DevRunCreateIn(project_id=uuid.uuid4(), requirement="做一个带校验的待办应用")
    assert payload.incremental is False
    assert payload.requirement_id is None


def test_dev_run_create_accepts_requirement_and_incremental():
    requirement_id = uuid.uuid4()
    payload = DevRunCreateIn(
        project_id=uuid.uuid4(),
        requirement="在已有代码上增加导出按钮",
        requirement_id=requirement_id,
        incremental=True,
    )
    assert payload.requirement_id == requirement_id
    assert payload.incremental is True


def test_dev_run_out_exposes_traceability_fields():
    fields = DevRunOut.model_fields
    for name in ("requirement_id", "base_commit", "skill_snapshot", "incremental"):
        assert name in fields


def test_project_skill_pin_must_be_positive():
    with pytest.raises(ValueError):
        ProjectSkillIn(skill_id=uuid.uuid4(), pinned_version=0)


def test_factor_list_sums_to_score():
    score, factors = score_for(pv=120, uv=40, sessions=70, errors=1)
    listed = _factor_list(factors)
    assert score == sum(item.score for item in listed)
    assert [item.key for item in listed] == ["uv", "depth", "quality", "return"]


@pytest.mark.parametrize(
    ("grade", "expected"),
    [("A", "保持投入"), ("B", "提升回访"), ("C", "先修错误"), ("D", "评估收缩")],
)
def test_suggestion_by_grade(grade: str, expected: str):
    score, factors = score_for(pv=10, uv=5, sessions=3, errors=2)
    assert _suggestion(score, grade, factors).action == expected
