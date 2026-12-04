"""M06：暴露给 Agent 的工作区工具（Day 11）。

这些工具是 Agent「能真的改代码」的唯一入口，因此安全边界全部复用 M06 已有的实现：

- 路径：`normalize_relative` + `resolve_in_workspace`（resolve 后比较前缀，防符号链接逃逸）；
- 命令：只经 `app.core.sandbox_client.run_command` 进入沙箱，命令白名单在沙箱侧；
- 权限：调用方（`agent_service`）已经校验过 `project:write`，这里只校验「项目属于该团队」。

工具失败**不抛给调用方**，而是转成 `ToolOutcome(ok=False)` 回给模型 —— 模型看到
「路径越界」「命令被拒」后会自己修正，这正是工具调用相比一次性生成的价值。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.errors import ProjectArchived, ProjectNotFound, WorkspaceFileNotFound
from app.core.sandbox_client import run_command
from app.core.tool_runtime import ToolContext, ToolOutcome, ToolSpec, register_tools
from app.modules.m01_users.repo import team_repo
from app.modules.m02_projects.repo import project_repo

from .workspace_service import (
    GIT_IDENTITY,
    IGNORED_TREE_NAMES,
    normalize_relative,
    resolve_in_workspace,
    workspace_root_dir,
)

MAX_OUTPUT_CHARS = 8000
MAX_READ_CHARS = 20000
MAX_LIST_ENTRIES = 200


async def _root(context: ToolContext) -> Path:
    """定位项目工作区；项目不存在/已归档/未初始化都给出明确错误。"""
    async with get_session_factory()() as session:
        project = await project_repo.get(
            session, project_id=context.project_id, team_id=context.team_id
        )
        if project is None:
            raise ProjectNotFound()
        if project.status == "archived":
            raise ProjectArchived()
        team = await team_repo.get(session, project.team_id)
        if team is None:
            raise ProjectNotFound()
    root = workspace_root_dir(team.slug, project.slug)
    if not root.is_dir():
        raise WorkspaceFileNotFound("工作区尚未初始化")
    return root


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n…（输出超过 {limit} 字符，已截断）"


async def _read_file(context: ToolContext, arguments: dict[str, Any]) -> ToolOutcome:
    relative = normalize_relative(str(arguments.get("path", "")))
    if not relative:
        return ToolOutcome(False, "必须提供文件路径（相对项目根目录）", "TOOL_ARGUMENTS_INVALID")
    root = await _root(context)
    target = resolve_in_workspace(root, relative)
    if not target.is_file():
        return ToolOutcome(False, f"文件不存在：{relative}", "WORKSPACE_FILE_NOT_FOUND")
    size = target.stat().st_size
    if size > get_settings().workspace_max_read_bytes:
        return ToolOutcome(
            False,
            f"文件 {size} 字节，超过读取上限 {get_settings().workspace_max_read_bytes} 字节",
            "WORKSPACE_FILE_TOO_LARGE",
        )
    raw = target.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return ToolOutcome(False, f"文件不是 UTF-8 文本：{relative}", "WORKSPACE_BINARY_FILE")

    start = arguments.get("start_line")
    end = arguments.get("end_line")
    if isinstance(start, int) and start > 0:
        lines = text.splitlines()
        end_line = end if isinstance(end, int) and end >= start else len(lines)
        text = "\n".join(lines[start - 1 : end_line])
    return ToolOutcome(True, _truncate(text, MAX_READ_CHARS))


async def _write_file(context: ToolContext, arguments: dict[str, Any]) -> ToolOutcome:
    relative = normalize_relative(str(arguments.get("path", "")))
    if not relative:
        return ToolOutcome(False, "必须提供文件路径（相对项目根目录）", "TOOL_ARGUMENTS_INVALID")
    content = arguments.get("content")
    if not isinstance(content, str):
        return ToolOutcome(False, "`content` 必须是字符串", "TOOL_ARGUMENTS_INVALID")
    root = await _root(context)
    target = resolve_in_workspace(root, relative)
    if content and len(content.encode("utf-8")) > get_settings().workspace_max_write_bytes:
        return ToolOutcome(
            False,
            f"内容超过写入上限 {get_settings().workspace_max_write_bytes} 字节",
            "WORKSPACE_FILE_TOO_LARGE",
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    # mkdir 之后重新 resolve：父目录如果是符号链接，这里仍会拦住
    target = resolve_in_workspace(root, relative)
    target.write_bytes(content.encode("utf-8"))
    return ToolOutcome(
        True, f"已写入 {relative}（{len(content.encode('utf-8'))} 字节）"
    )


async def _list_dir(context: ToolContext, arguments: dict[str, Any]) -> ToolOutcome:
    relative = normalize_relative(str(arguments.get("path", "")))
    depth = arguments.get("depth", 1)
    if not isinstance(depth, int) or depth < 1:
        depth = 1
    depth = min(depth, 3)
    root = await _root(context)
    start = resolve_in_workspace(root, relative)
    if not start.is_dir():
        return ToolOutcome(False, f"目录不存在：{relative or '.'}", "WORKSPACE_FILE_NOT_FOUND")

    collected: list[str] = []

    def walk(directory: Path, prefix: str, level: int) -> None:
        if len(collected) >= MAX_LIST_ENTRIES:
            return
        try:
            entries = sorted(
                directory.iterdir(), key=lambda item: (item.is_file(), item.name)
            )
        except OSError:
            return
        for entry in entries:
            if entry.name in IGNORED_TREE_NAMES:
                continue
            rel = f"{prefix}{entry.name}"
            collected.append(rel + ("/" if entry.is_dir() else ""))
            if len(collected) >= MAX_LIST_ENTRIES:
                return
            if entry.is_dir() and not entry.is_symlink() and level < depth:
                walk(entry, f"{rel}/", level + 1)

    walk(start, f"{relative}/" if relative else "", 1)
    if not collected:
        return ToolOutcome(True, "（空目录）")
    suffix = "\n…（条目过多，已截断）" if len(collected) >= MAX_LIST_ENTRIES else ""
    return ToolOutcome(True, _truncate("\n".join(collected) + suffix, MAX_READ_CHARS))


async def _run_command(context: ToolContext, arguments: dict[str, Any]) -> ToolOutcome:
    argv = arguments.get("argv")
    if not isinstance(argv, list) or not argv or not all(isinstance(x, str) for x in argv):
        return ToolOutcome(
            False,
            "`argv` 必须是字符串数组，例如 [\"pytest\", \"-q\"]",
            "TOOL_ARGUMENTS_INVALID",
        )
    timeout = arguments.get("timeout_seconds", 60)
    if not isinstance(timeout, int):
        timeout = 60
    timeout = max(1, min(timeout, 120))
    root = await _root(context)
    result = await run_command(
        cwd=str(root), argv=argv, timeout_seconds=timeout, env=dict(GIT_IDENTITY)
    )
    body = _truncate(
        f"exit_code={result.exit_code} timed_out={result.timed_out}\n"
        f"stdout:\n{result.stdout or '(空)'}\n"
        f"stderr:\n{result.stderr or '(空)'}",
        MAX_OUTPUT_CHARS,
    )
    return ToolOutcome(
        ok=result.ok,
        content=body,
        exit_code=result.exit_code,
        error_code=None if result.ok else "TOOL_COMMAND_FAILED",
        duration_ms=result.duration_ms,
    )


async def _git(root: Path, args: list[str]) -> ToolOutcome:
    result = await run_command(
        cwd=str(root), argv=["git", *args], timeout_seconds=60, env=dict(GIT_IDENTITY)
    )
    return ToolOutcome(
        ok=result.ok,
        content=_truncate((result.stdout + result.stderr).strip() or "（无输出）"),
        exit_code=result.exit_code,
        error_code=None if result.ok else "TOOL_COMMAND_FAILED",
        duration_ms=result.duration_ms,
    )


async def _git_status(context: ToolContext, arguments: dict[str, Any]) -> ToolOutcome:
    return await _git(await _root(context), ["status", "--short"])


async def _git_diff(context: ToolContext, arguments: dict[str, Any]) -> ToolOutcome:
    root = await _root(context)
    args = ["diff", "--no-color"]
    relative = normalize_relative(str(arguments.get("path", "")))
    if relative:
        args.extend(["--", relative])
    return await _git(root, args)


async def _git_commit(context: ToolContext, arguments: dict[str, Any]) -> ToolOutcome:
    message = arguments.get("message")
    if not isinstance(message, str) or not message.strip():
        return ToolOutcome(False, "`message` 不能为空", "TOOL_ARGUMENTS_INVALID")
    root = await _root(context)
    added = await run_command(
        cwd=str(root), argv=["git", "add", "-A"], timeout_seconds=60, env=dict(GIT_IDENTITY)
    )
    if not added.ok:
        return ToolOutcome(False, added.stderr or "git add 失败", "TOOL_COMMAND_FAILED")
    committed = await _git(root, ["commit", "-m", message.strip()[:200]])
    if committed.ok:
        sha = await _git(root, ["rev-parse", "HEAD"])
        if sha.ok:
            committed = ToolOutcome(True, f"{committed.content}\nsha={sha.content.strip()}")
    return committed


_SPECS = [
    ToolSpec(
        name="read_file",
        description="读取项目工作区里的 UTF-8 文本文件，可选按行截取。路径必须相对项目根目录。",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "相对项目根目录的文件路径"},
                "start_line": {"type": "integer", "minimum": 1},
                "end_line": {"type": "integer", "minimum": 1},
            },
            "required": ["path"],
        },
        handler=_read_file,
    ),
    ToolSpec(
        name="write_file",
        description="写入（覆盖）工作区文件，自动创建父目录。修改已有文件前先 read_file 看清楚内容。",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "相对项目根目录的文件路径"},
                "content": {"type": "string", "description": "完整文件内容"},
            },
            "required": ["path", "content"],
        },
        handler=_write_file,
    ),
    ToolSpec(
        name="list_dir",
        description="列出目录内容（目录以 / 结尾），depth 最大 3。",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "相对路径，空字符串表示项目根目录"},
                "depth": {"type": "integer", "minimum": 1, "maximum": 3},
            },
        },
        handler=_list_dir,
    ),
    ToolSpec(
        name="run_command",
        description="在项目工作区中执行白名单命令（git/node/npm/pnpm/python/pytest/pip/ls/cat/grep/find/mkdir/cp/mv/rm 等），仅限本地、不联网。",
        parameters={
            "type": "object",
            "properties": {
                "argv": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "命令与参数数组，例如 [\"pytest\", \"-q\"]",
                },
                "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 120},
            },
            "required": ["argv"],
        },
        handler=_run_command,
    ),
    ToolSpec(
        name="git_status",
        description="查看工作区 git 状态（短格式）。",
        parameters={"type": "object", "properties": {}},
        handler=_git_status,
    ),
    ToolSpec(
        name="git_diff",
        description="查看未暂存变更的 diff，可指定单个路径。",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
        },
        handler=_git_diff,
    ),
    ToolSpec(
        name="git_commit",
        description="暂存全部变更并提交，返回 commit sha。",
        parameters={
            "type": "object",
            "properties": {"message": {"type": "string"}},
            "required": ["message"],
        },
        handler=_git_commit,
    ),
]


def register_workspace_tools() -> None:
    """由组合根（`app.main`）调用；重复调用是幂等的。"""
    from app.core.tool_runtime import _REGISTRY

    for spec in _SPECS:
        if spec.name not in _REGISTRY:
            register_tools([spec])
