"""M06 开发工作区（Day 5）。

三条硬规则（ADR-019）：
1. **路径先校验再落盘**：所有 `path` 都是相对项目根的 POSIX 路径，`..`、绝对路径、
   符号链接逃逸一律 400；校验的是 `resolve()` 之后的真实路径，不是字符串。
2. **命令只在沙箱里跑**：`git` / `npm` / `pytest` 全部走 `sandbox_client.run_command`，
   沙箱不可达就 503，绝不本地 `subprocess`。
3. **目录由 (team, project) 推导，不落库**：`/workspaces/<team_slug>/<project_slug>`，
   项目改名不移动目录，路径永远可重建。这也是为什么没有 `m06_*` 表。
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path, PurePosixPath

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import (
    ProjectArchived,
    ProjectNotFound,
    TeamRequired,
    ValidationFailed,
    WorkspaceBinaryFile,
    WorkspaceCommandDenied,
    WorkspaceFileNotFound,
    WorkspaceFileTooLarge,
    WorkspacePathEscape,
)
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.core.sandbox_client import run_command
from app.modules.m01_users.repo import team_repo
from app.modules.m02_projects.models.project import Project
from app.modules.m02_projects.repo import project_repo
from app.modules.m02_projects.service import project_access

from ..schemas.workspace import (
    CommitOut,
    ExecOut,
    FileOut,
    GitCommitEntry,
    GitDiffOut,
    GitLogOut,
    GitStatusEntry,
    GitStatusOut,
    TreeEntry,
    TreeOut,
    WorkspaceOut,
)

# 目录树里不展示的目录：`.git` 体积大且是内部状态，其余是构建产物。
IGNORED_TREE_NAMES = frozenset(
    {".git", "node_modules", "__pycache__", ".venv", ".next", "dist", ".pytest_cache"}
)

# 新建工作区时写入，避免把构建产物与本地密钥提交进仓库。
GITIGNORE_CONTENT = """\
# 由 AI Software Factory 生成（Day 5）
node_modules/
.next/
dist/
build/
__pycache__/
.venv/
.pytest_cache/
*.pyc
.env
.env.*
!.env.example
"""

GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "AI Software Factory",
    "GIT_AUTHOR_EMAIL": "agent@aifactory.local",
    "GIT_COMMITTER_NAME": "AI Software Factory",
    "GIT_COMMITTER_EMAIL": "agent@aifactory.local",
}

O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


# ------------------------------- 路径与加载 -------------------------------
def normalize_relative(raw: str) -> str:
    """把外部传入的 `path` 归一为相对路径，越界直接 400。"""
    if raw is None:
        return ""
    value = raw.strip().replace("\\", "/")
    if value in {"", ".", "./"}:
        return ""
    # Windows 盘符（C:/...）在 POSIX 下不算绝对路径，但对工作区毫无意义，直接拒绝。
    if len(value) >= 2 and value[1] == ":":
        raise WorkspacePathEscape("路径不允许包含盘符")
    if "\x00" in value:
        raise WorkspacePathEscape("路径包含非法字符")
    pure = PurePosixPath(value)
    if pure.is_absolute():
        raise WorkspacePathEscape("路径必须是相对项目根目录的路径")
    parts = [part for part in pure.parts if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise WorkspacePathEscape("路径不允许包含 ..")
    if parts and parts[0] == ".git":
        raise WorkspacePathEscape(".git 内部文件不对外开放")
    return "/".join(parts)


async def _load_project(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID
) -> Project:
    if principal.active_team_id is None:
        raise TeamRequired()
    project = await project_repo.get(
        session, project_id=project_id, team_id=principal.active_team_id
    )
    if project is None:
        raise ProjectNotFound()
    return project


async def _team_slug(session: AsyncSession, project: Project) -> str:
    team = await team_repo.get(session, project.team_id)
    if team is None:
        # 项目外键指向不存在的团队，只可能是数据被手工改坏
        raise ProjectNotFound()
    return team.slug


def workspace_root_dir(team_slug: str, project_slug: str) -> Path:
    return get_settings().workspace_root / team_slug / project_slug


def resolve_in_workspace(root: Path, relative: str) -> Path:
    """`resolve()` 之后再比较前缀 —— 这是防符号链接逃逸的唯一可靠做法。"""
    root_resolved = root.resolve()
    candidate = (root_resolved / relative).resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise WorkspacePathEscape("路径超出项目工作区范围")
    return candidate


def _guard_archived(project: Project) -> None:
    if project.status == "archived":
        raise ProjectArchived("项目已归档，工作区只读")


def _assert_text(raw: bytes) -> None:
    if b"\x00" in raw[:8000]:
        raise WorkspaceBinaryFile()


# ------------------------------- Git 与命令 -------------------------------
async def _git(root: Path, args: list[str], *, timeout_seconds: int = 30):
    return await run_command(
        cwd=str(root),
        argv=["git", *args],
        timeout_seconds=timeout_seconds,
        env=GIT_IDENTITY,
    )


async def _git_or_fail(root: Path, args: list[str], *, timeout_seconds: int = 30) -> str:
    result = await _git(root, args, timeout_seconds=timeout_seconds)
    if result.exit_code != 0:
        raise WorkspaceCommandDenied(
            f"git {' '.join(args[:2])} 执行失败",
            details={
                "exit_code": result.exit_code,
                "stderr": result.stderr[-2000:],
            },
        )
    return result.stdout


async def _branch_name(root: Path) -> str:
    result = await _git(root, ["rev-parse", "--abbrev-ref", "HEAD"])
    return result.stdout.strip() or "main"


async def _head(root: Path) -> str | None:
    result = await _git(root, ["rev-parse", "HEAD"])
    if result.exit_code != 0:
        return None
    return result.stdout.strip() or None


async def _is_initialized(root: Path) -> bool:
    return (root / ".git").is_dir()


# --------------------------------- 对外接口 --------------------------------
async def ensure_workspace(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID
) -> WorkspaceOut:
    """幂等：目录、Git 仓库、.gitignore、首个提交都在这里补齐。"""
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:write"
    )
    _guard_archived(project)
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    root.mkdir(parents=True, exist_ok=True)

    created_git = False
    if not await _is_initialized(root):
        await _git_or_fail(root, ["init", "-b", "main"])
        created_git = True

    gitignore = root / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text(GITIGNORE_CONTENT, encoding="utf-8")
        created_git = True

    if created_git:
        status = await _git(root, ["status", "--porcelain"])
        if status.stdout.strip():
            await _git_or_fail(root, ["add", "-A"])
            await _git_or_fail(root, ["commit", "-m", "chore: initialize workspace"])

    return WorkspaceOut(
        project_id=project_id,
        path=str(root),
        initialized=await _is_initialized(root),
        branch=await _branch_name(root) if await _is_initialized(root) else None,
        head=await _head(root),
    )


async def get_workspace(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID
) -> WorkspaceOut:
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:read"
    )
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    initialized = root.is_dir() and await _is_initialized(root)
    return WorkspaceOut(
        project_id=project_id,
        path=str(root),
        initialized=initialized,
        branch=await _branch_name(root) if initialized else None,
        head=await _head(root) if initialized else None,
    )


async def current_commit(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID
) -> str | None:
    """当前 HEAD 提交（未初始化返回 None），用于增量开发的 base_commit。"""
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:read"
    )
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    if not root.is_dir() or not await _is_initialized(root):
        return None
    return await _head(root)


async def list_tree(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID, path: str = ""
) -> TreeOut:
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:read"
    )
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    if not root.is_dir():
        raise WorkspaceFileNotFound("工作区尚未初始化")

    settings = get_settings()
    relative = normalize_relative(path)
    base = resolve_in_workspace(root, relative)
    if not base.is_dir():
        raise WorkspaceFileNotFound("目录不存在")

    entries: list[TreeEntry] = []
    truncated = False
    for current_dir, dir_names, file_names in os.walk(base):
        depth = len(Path(current_dir).relative_to(base).parts)
        if depth >= settings.workspace_max_tree_depth:
            dir_names[:] = []
        dir_names[:] = sorted(name for name in dir_names if name not in IGNORED_TREE_NAMES)
        for name in dir_names:
            entries.append(
                TreeEntry(path=_rel(root, Path(current_dir) / name), name=name, kind="dir")
            )
            if len(entries) >= settings.workspace_max_tree_entries:
                truncated = True
                break
        if truncated:
            break
        for name in sorted(file_names):
            target = Path(current_dir) / name
            size = target.stat().st_size if target.exists() else None
            entries.append(
                TreeEntry(
                    path=_rel(root, target), name=name, kind="file", size=size
                )
            )
            if len(entries) >= settings.workspace_max_tree_entries:
                truncated = True
                break
        if truncated:
            break

    return TreeOut(path=relative, entries=entries, truncated=truncated)


def _rel(root: Path, target: Path) -> str:
    return target.relative_to(root).as_posix()


async def read_file(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID, path: str
) -> FileOut:
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:read"
    )
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    relative = normalize_relative(path)
    if not relative:
        raise ValidationFailed("必须指定文件路径")
    target = resolve_in_workspace(root, relative)
    if not target.is_file():
        raise WorkspaceFileNotFound()

    settings = get_settings()
    size = target.stat().st_size
    if size > settings.workspace_max_read_bytes:
        raise WorkspaceFileTooLarge(
            f"文件 {size} 字节，超过读取上限 {settings.workspace_max_read_bytes} 字节"
        )

    fd = os.open(target, os.O_RDONLY | O_NOFOLLOW)
    try:
        raw = os.read(fd, size + 1)
    finally:
        os.close(fd)

    _assert_text(raw)
    return FileOut(
        path=relative,
        size=len(raw),
        content=raw.decode("utf-8", errors="replace"),
        truncated=False,
    )


async def write_file(
    session: AsyncSession,
    principal: Principal,
    project_id: uuid.UUID,
    *,
    path: str,
    content: str,
    commit_message: str | None = None,
) -> FileOut:
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:write"
    )
    _guard_archived(project)
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    relative = normalize_relative(path)
    if not relative:
        raise ValidationFailed("必须指定文件路径")

    payload = content.encode("utf-8")
    settings = get_settings()
    if len(payload) > settings.workspace_max_write_bytes:
        raise WorkspaceFileTooLarge(
            f"内容 {len(payload)} 字节，超过写入上限 {settings.workspace_max_write_bytes} 字节"
        )

    root.mkdir(parents=True, exist_ok=True)
    target = resolve_in_workspace(root, relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | O_NOFOLLOW, 0o644)
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)

    if commit_message:
        await commit(session, principal, project_id, message=commit_message)

    return FileOut(path=relative, size=len(payload), content=content, truncated=False)


async def delete_file(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID, path: str
) -> None:
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:write"
    )
    _guard_archived(project)
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    relative = normalize_relative(path)
    if not relative:
        raise ValidationFailed("不能删除工作区根目录")
    target = resolve_in_workspace(root, relative)
    if not target.exists():
        raise WorkspaceFileNotFound()
    if target.is_dir():
        try:
            target.rmdir()
        except OSError as exc:
            raise ValidationFailed("目录非空，先删除其中文件") from exc
    else:
        target.unlink()


async def git_status(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID
) -> GitStatusOut:
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:read"
    )
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    if not await _is_initialized(root):
        raise WorkspaceFileNotFound("工作区尚未初始化")

    result = await _git(root, ["status", "--porcelain=v1", "-b"])
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    branch = "main"
    entries: list[GitStatusEntry] = []
    for line in lines:
        if line.startswith("## "):
            head = line[3:].split("...")[0].strip()
            branch = head or "main"
            continue
        entries.append(GitStatusEntry(status=line[:2], path=line[3:].strip()))
    return GitStatusOut(branch=branch, dirty=bool(entries), entries=entries)


MAX_DIFF_CHARS = 200_000


async def git_diff(
    session: AsyncSession,
    principal: Principal,
    project_id: uuid.UUID,
    *,
    path: str = "",
) -> GitDiffOut:
    """返回未提交变更的 unified diff（相对 HEAD，含暂存与未暂存）。

    未跟踪文件在 `git diff` 里是空的 —— 这里补一份「新增文件」的合成 diff，
    让界面上的「查看 diff」对新文件也有意义。空 path 表示整个工作区。
    """
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:read"
    )
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    if not await _is_initialized(root):
        raise WorkspaceFileNotFound("工作区尚未初始化")

    relative = normalize_relative(path)
    args = ["diff", "--no-color", "HEAD"]
    if relative:
        args += ["--", relative]
    result = await _git(root, args)
    text = result.stdout

    async def _untracked_diff(rel_path: str) -> str:
        target = resolve_in_workspace(root, rel_path)
        if not target.is_file():
            return ""
        raw = target.read_bytes()
        _assert_text(raw)
        body = raw.decode("utf-8", errors="replace")
        lines = body.splitlines()
        return (
            f"diff --git a/{rel_path} b/{rel_path}\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            f"+++ b/{rel_path}\n"
            f"@@ -0,0 +1,{max(1, len(lines))} @@\n"
            + "".join(f"+{line}\n" for line in lines)
        )

    if not text.strip() and relative:
        status = await _git(root, ["status", "--porcelain=v1", "--", relative])
        if status.stdout.lstrip().startswith("??"):
            text = await _untracked_diff(relative)
    elif not relative:
        # 全量 diff 也要覆盖未跟踪文件（git diff 不含它们）。
        status = await _git(root, ["status", "--porcelain=v1"])
        for line in status.stdout.splitlines()[:50]:
            if not line.startswith("?? "):
                continue
            text += await _untracked_diff(line[3:].strip())

    truncated = len(text) > MAX_DIFF_CHARS
    return GitDiffOut(path=relative, diff=text[:MAX_DIFF_CHARS], truncated=truncated)


async def git_log(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID, *, limit: int = 20
) -> GitLogOut:
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:read"
    )
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    result = await _git(
        root,
        ["log", f"-n{max(1, min(limit, 100))}", "--pretty=format:%H%x09%an%x09%cI%x09%s"],
    )
    if result.exit_code != 0:
        # 空仓库（还没有提交）是合法状态，不是错误
        return GitLogOut(entries=[])
    entries: list[GitCommitEntry] = []
    for line in result.stdout.splitlines():
        parts = line.split("\t", 3)
        if len(parts) != 4:
            continue
        entries.append(
            GitCommitEntry(sha=parts[0], author=parts[1], committed_at=parts[2], subject=parts[3])
        )
    return GitLogOut(entries=entries)


async def commit(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID, *, message: str
) -> CommitOut:
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:write"
    )
    _guard_archived(project)
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    if not await _is_initialized(root):
        raise WorkspaceFileNotFound("工作区尚未初始化")

    await _git_or_fail(root, ["add", "-A"])
    staged = await _git(root, ["diff", "--cached", "--name-only"])
    files_changed = len([line for line in staged.stdout.splitlines() if line.strip()])
    if files_changed == 0:
        raise ValidationFailed("没有需要提交的变更")

    await _git_or_fail(root, ["commit", "-m", message])
    sha = (await _git(root, ["rev-parse", "HEAD"])).stdout.strip()
    return CommitOut(sha=sha, message=message, files_changed=files_changed)


async def exec_command(
    session: AsyncSession, principal: Principal, project_id: uuid.UUID, *, payload
) -> ExecOut:
    project = await project_access.require_project_permission(
        session, principal, project_id, "project:write"
    )
    _guard_archived(project)
    team_slug = await _team_slug(session, project)
    root = workspace_root_dir(team_slug, project.slug)
    if not root.is_dir():
        raise WorkspaceFileNotFound("工作区尚未初始化")

    result = await run_command(
        cwd=str(root),
        argv=payload.argv,
        timeout_seconds=payload.timeout_seconds,
        env=payload.env,
    )
    return ExecOut(
        exit_code=result.exit_code,
        stdout=result.stdout,
        stderr=result.stderr,
        duration_ms=result.duration_ms,
        truncated=result.truncated,
        timed_out=result.timed_out,
    )


#: 增量开发上下文只读这些后缀，避免把二进制塞进提示词。
_CONTEXT_SUFFIXES = {
    ".py", ".md", ".txt", ".json", ".toml", ".yaml", ".yml", ".html", ".css",
    ".js", ".jsx", ".ts", ".tsx", ".sql", ".sh", ".dockerfile",
}
_CONTEXT_MAX_FILES = 20
_CONTEXT_MAX_CHARS = 12_000
_CONTEXT_MAX_FILE_BYTES = 100_000


async def incremental_context(
    session: AsyncSession, *, project_id: uuid.UUID, team_id: uuid.UUID
) -> str:
    """把工作区已有文本文件限量拼成增量开发上下文（供 M03 的 WorkspacePort 调用）。"""
    project = await project_repo.get(session, project_id=project_id, team_id=team_id)
    team = await team_repo.get(session, team_id)
    if project is None or team is None:
        return ""
    root = workspace_root_dir(team.slug, project.slug)
    if not root.is_dir():
        return ""
    chunks: list[str] = []
    total = 0
    for path in sorted(root.rglob("*")):
        if len(chunks) >= _CONTEXT_MAX_FILES:
            break
        if not path.is_file() or ".git" in path.parts:
            continue
        if path.suffix.lower() not in _CONTEXT_SUFFIXES:
            continue
        try:
            if path.stat().st_size > _CONTEXT_MAX_FILE_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = path.relative_to(root).as_posix()
        block = f"### {rel}\n```\n{text}\n```"
        if total + len(block) > _CONTEXT_MAX_CHARS:
            break
        chunks.append(block)
        total += len(block)
    if not chunks:
        return ""
    return (
        "以下是当前工作区已有的代码文件（增量开发，请在此基础上修改，"
        "不要重写无关文件）：\n\n" + "\n\n".join(chunks)
    )
