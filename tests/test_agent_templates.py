"""内置 Agent 模板的契约测试（纯常量，不碰数据库）。

为什么值得单独测：模板是「一键生产」的默认起点，如果 Coder 模板又变成空工具集，
用户从模板创建后一键生产会在开发阶段被 `DEV_AGENT_MISSING` 拦下（历史上就发生过）。
"""

from __future__ import annotations

from app.modules.m03_agents.service.dev_service import CODER_REQUIRED_TOOLS
from app.modules.m03_agents.service.templates import AGENT_TEMPLATES, list_templates
from app.modules.m06_workspace.service.workspace_tools import _SPECS

REGISTERED_TOOLS = {spec.name for spec in _SPECS}


def _by_key(key: str) -> dict:
    for item in AGENT_TEMPLATES:
        if item["key"] == key:
            return item
    raise AssertionError(f"缺少内置模板 {key}")


def test_four_pipeline_roles_have_templates() -> None:
    assert {item["key"] for item in AGENT_TEMPLATES} == {
        "planner",
        "architect",
        "coder",
        "tester",
    }
    # key 与 role 同名：前端用 key 当 role 提交，错位会让角色判定失效
    assert all(item["key"] == item["role"] for item in AGENT_TEMPLATES)


def test_every_template_has_prompt_and_known_tools() -> None:
    for item in AGENT_TEMPLATES:
        assert item["system_prompt"].strip(), f"{item['key']} 模板缺系统提示词"
        assert set(item["tools"]) <= REGISTERED_TOOLS, (
            f"{item['key']} 模板引用了未注册的工具："
            f"{sorted(set(item['tools']) - REGISTERED_TOOLS)}"
        )


def test_coder_template_satisfies_development_gate() -> None:
    coder = _by_key("coder")
    # 这是 dev_service._resolve_agents 的前置条件，模板必须满足，否则一键生产必然失败
    assert set(CODER_REQUIRED_TOOLS) <= set(coder["tools"])


def test_read_only_roles_do_not_get_workspace_tools() -> None:
    for key in ("planner", "architect"):
        assert _by_key(key)["tools"] == [], f"{key} 不应该带工作区工具"


def test_tester_can_read_the_workspace() -> None:
    assert "read_file" in _by_key("tester")["tools"]


def test_list_templates_returns_copies() -> None:
    items = list_templates()
    items[0]["tools"].append("write_file")
    assert AGENT_TEMPLATES[0]["tools"] == []
