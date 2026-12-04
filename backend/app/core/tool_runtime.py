"""Agent 工具注册表（Day 11）。

为什么放在 `core` 而不是 M03：
M03（Agent）**不能依赖 M06（工作区）**——`.importlinter` 的
`m03-does-not-depend-on-workspace` 契约把这条边界钉死了。但工具本来就是
「Agent 的决策」+「工作区的执行」的组合，于是这里只放**协议与注册表**：

- M06 在模块导入时把「读文件 / 写文件 / 跑命令」等实现注册进来；
- M03 只依赖本文件，拿到 `ToolSpec`（给模型看的 JSON Schema）并调用
  `execute_tool`；
- 装配发生在 `app.main`（组合根），两边都不认识对方的类型。

这样测试也可以直接注册一个假的工具来验证 Agent 的循环，不需要真的起沙箱。
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from app.core.errors import AppError


@dataclass(frozen=True, slots=True)
class ToolContext:
    """一次工具调用需要的身份：团队 + 项目工作区。"""

    team_id: uuid.UUID
    project_id: uuid.UUID


@dataclass(frozen=True, slots=True)
class ToolOutcome:
    """工具执行结果。`content` 会原样回给模型，所以必须是可读文本。"""

    ok: bool
    content: str
    error_code: str | None = None
    exit_code: int | None = None
    duration_ms: int = 0


ToolHandler = Callable[[ToolContext, dict[str, Any]], Awaitable[ToolOutcome]]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler

    def schema(self) -> dict[str, Any]:
        """OpenAI function-calling 的工具描述格式。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


_REGISTRY: dict[str, ToolSpec] = {}


def register_tool(spec: ToolSpec, *, replace: bool = False) -> None:
    if not replace and spec.name in _REGISTRY:
        raise RuntimeError(f"工具重复注册：{spec.name}")
    _REGISTRY[spec.name] = spec


def register_tools(specs: list[ToolSpec]) -> None:
    for spec in specs:
        register_tool(spec)


def available_tool_names() -> list[str]:
    return sorted(_REGISTRY)


def missing_tools(names: list[str]) -> list[str]:
    return [name for name in names if name not in _REGISTRY]


def specs_for(names: list[str]) -> list[ToolSpec]:
    """按 Agent 配置的顺序取工具；顺序会影响模型看到的工具列表，保持稳定。"""
    missing = missing_tools(names)
    if missing:
        raise KeyError(f"未注册的工具：{', '.join(missing)}")
    return [_REGISTRY[name] for name in names]


async def execute_tool(
    name: str, context: ToolContext, arguments: dict[str, Any]
) -> ToolOutcome:
    spec = _REGISTRY.get(name)
    if spec is None:
        return ToolOutcome(
            ok=False,
            content=f"工具 {name} 不存在或已下线，请换一个工具或直接回答。",
            error_code="TOOL_NOT_FOUND",
        )
    try:
        return await spec.handler(context, arguments)
    except AppError as exc:
        # 工具的可预期失败（路径越界、命令被拒、文件不存在）要回给模型，
        # 让它自己换路径/换命令，而不是把整次运行标成平台错误。
        return ToolOutcome(ok=False, content=str(exc.message), error_code=exc.code)


def reset_registry() -> None:
    """只给测试用：清空注册表，避免用例之间相互污染。"""
    _REGISTRY.clear()
