"""工具注册表：协议、查找、错误映射。

这些用例不碰数据库、不碰沙箱：注册一个假工具就能验证 M03 依赖的全部行为。
"""

from __future__ import annotations

import uuid

import pytest

from app.core.errors import WorkspacePathEscape
from app.core.tool_runtime import (
    ToolContext,
    ToolOutcome,
    ToolSpec,
    available_tool_names,
    execute_tool,
    missing_tools,
    register_tool,
    reset_registry,
    specs_for,
)

CTX = ToolContext(team_id=uuid.uuid4(), project_id=uuid.uuid4())


@pytest.fixture(autouse=True)
def _clean_registry():
    reset_registry()
    yield
    reset_registry()


def _spec(name: str = "echo", handler=None) -> ToolSpec:
    async def default_handler(_ctx: ToolContext, args: dict) -> ToolOutcome:
        return ToolOutcome(ok=True, content=str(args.get("text", "")), duration_ms=3)

    return ToolSpec(
        name=name,
        description="回显文本",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
        handler=handler or default_handler,
    )


def test_schema_is_openai_shape() -> None:
    spec = _spec()
    assert spec.schema() == {
        "type": "function",
        "function": {
            "name": "echo",
            "description": "回显文本",
            "parameters": spec.parameters,
        },
    }


def test_register_and_list_sorted() -> None:
    register_tool(_spec("write_file"))
    register_tool(_spec("read_file"))
    assert available_tool_names() == ["read_file", "write_file"]
    assert missing_tools(["read_file", "nope"]) == ["nope"]


def test_duplicate_registration_is_rejected() -> None:
    register_tool(_spec())
    with pytest.raises(RuntimeError, match="重复注册"):
        register_tool(_spec())
    # replace=True 是给测试/热重载用的显式覆盖
    register_tool(_spec(), replace=True)


def test_specs_for_keeps_requested_order() -> None:
    register_tool(_spec("a"))
    register_tool(_spec("b"))
    assert [spec.name for spec in specs_for(["b", "a"])] == ["b", "a"]
    with pytest.raises(KeyError, match="未注册"):
        specs_for(["missing"])


@pytest.mark.anyio
async def test_execute_unknown_tool_is_a_tool_error_not_an_exception() -> None:
    outcome = await execute_tool("nope", CTX, {})
    assert outcome.ok is False
    assert outcome.error_code == "TOOL_NOT_FOUND"
    assert "不存在" in outcome.content


@pytest.mark.anyio
async def test_execute_passes_context_and_arguments() -> None:
    seen: dict = {}

    async def handler(ctx: ToolContext, args: dict) -> ToolOutcome:
        seen["ctx"] = ctx
        seen["args"] = args
        return ToolOutcome(ok=True, content="done", exit_code=0, duration_ms=12)

    register_tool(_spec(handler=handler))
    outcome = await execute_tool("echo", CTX, {"text": "hi"})
    assert outcome == ToolOutcome(ok=True, content="done", exit_code=0, duration_ms=12)
    assert seen["ctx"] == CTX
    assert seen["args"] == {"text": "hi"}


@pytest.mark.anyio
async def test_app_error_becomes_an_outcome_for_the_model() -> None:
    async def handler(_ctx: ToolContext, _args: dict) -> ToolOutcome:
        raise WorkspacePathEscape(details={"path": "../x"})

    register_tool(_spec(handler=handler))
    outcome = await execute_tool("echo", CTX, {})
    assert outcome.ok is False
    assert outcome.error_code == "WORKSPACE_PATH_ESCAPE"
    assert "路径" in outcome.content
