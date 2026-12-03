"""命令执行的唯一入口：白名单 + 路径校验 + 资源上限。

这个模块是安全边界本身，所以规则都写在服务端、**不信任调用方**：
backend 传来的 argv 可能来自模型，模型会尝试 `cat /etc/passwd`、`git -C ../../..`，
这些都必须在这里被挡住，而不是指望 prompt 里写了「不要越界」。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

WORKSPACE_ROOT = Path(os.environ.get("WORKSPACE_ROOT", "/workspaces")).resolve()

MAX_TIMEOUT_SECONDS = 120
MIN_TIMEOUT_SECONDS = 1
MAX_OUTPUT_BYTES = 256 * 1024
MAX_ARGV_LENGTH = 64
MAX_ENV_ENTRIES = 32

# 允许的命令：都是「开发者日常会用到、且参数可以检查」的那些。
# 没有 sh/bash —— 有了 shell 就有管道、重定向与 `;` 注入，白名单形同虚设。
ALLOWED_COMMANDS = frozenset(
    {
        "git",
        "node",
        "npm",
        "npx",
        "pnpm",
        "python",
        "python3",
        "pytest",
        "pip",
        "ls",
        "cat",
        "head",
        "tail",
        "wc",
        "grep",
        "find",
        "mkdir",
        "cp",
        "mv",
        "rm",
        "test",
        "printf",
    }
)

# git 的子命令也分层：本地操作放开，涉及网络与凭据一律拒绝。
# V1.0 的工作区不需要 push/fetch（Day 16 起由受控部署服务处理远端），
# 但 `git clone` / `git fetch` 会把内网可达性变成外联能力，必须在沙箱这一层关掉。
DENIED_GIT_SUBCOMMANDS = frozenset(
    {
        "push",
        "fetch",
        "pull",
        "clone",
        "remote",
        "submodule",
        "credential",
        "daemon",
        "archive",
        "send-email",
        "request-pull",
    }
)

# `-c core.pager=...` / `-c core.hooksPath=...` 能让 git 执行任意命令，禁止。
DENIED_GIT_OPTIONS = frozenset({"-c", "--config-env", "--exec-path"})

# 这些 git 全局选项带一个值，解析子命令时要跳过它们的值
GIT_OPTIONS_WITH_VALUE = frozenset({"-C", "--git-dir", "--work-tree", "--namespace"})

# 只允许这些环境变量透传：Agent 不该需要数据库连接串或平台密钥。
ALLOWED_ENV_KEYS = frozenset(
    {
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
        "GIT_TERMINAL_PROMPT",
        "NODE_ENV",
        "PYTHONPATH",
        "PYTHONUNBUFFERED",
        "LANG",
        "LC_ALL",
        "TZ",
    }
)


class SandboxError(Exception):
    """沙箱拒绝执行。`code` 与 `API_CONVENTIONS.md` §8 对齐。"""

    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class ExecResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    truncated: bool
    timed_out: bool


def _is_inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def resolve_cwd(raw: str) -> Path:
    """`cwd` 必须是 WORKSPACE_ROOT 下的真实路径（符号链接也会被 realpath 展开）。"""
    if not raw:
        raise SandboxError("WORKSPACE_PATH_ESCAPE", "cwd 不能为空")
    if "\x00" in raw:
        raise SandboxError("WORKSPACE_PATH_ESCAPE", "cwd 含非法字符")
    candidate = Path(raw)
    if not candidate.is_absolute():
        raise SandboxError("WORKSPACE_PATH_ESCAPE", "cwd 必须是绝对路径")
    resolved = candidate.resolve()
    if not _is_inside(resolved, WORKSPACE_ROOT) and resolved != WORKSPACE_ROOT:
        raise SandboxError("WORKSPACE_PATH_ESCAPE", "cwd 越出工作区")
    if not resolved.is_dir():
        raise SandboxError("WORKSPACE_PATH_ESCAPE", f"目录不存在：{resolved}")
    return resolved


def _looks_like_relative_traversal(arg: str) -> bool:
    """只拦「像路径且真的在往上跳」的参数，避免误伤 `git commit -m "fix .."`。"""
    if arg in {"..", "."} or arg.startswith("../") or arg.startswith("./../"):
        return True
    return "/../" in arg or arg.endswith("/..")


def _git_subcommand(args: list[str]) -> str | None:
    index = 0
    while index < len(args):
        arg = args[index]
        if arg.startswith("-"):
            index += 2 if arg in GIT_OPTIONS_WITH_VALUE else 1
            continue
        return arg
    return None


def _check_git(args: list[str]) -> None:
    for arg in args:
        if arg in DENIED_GIT_OPTIONS:
            raise SandboxError(
                "WORKSPACE_COMMAND_DENIED",
                f"git 选项不允许：{arg}（它可以让 git 执行任意命令）",
            )
        if arg.startswith("--config-env=") or arg.startswith("--exec-path="):
            raise SandboxError("WORKSPACE_COMMAND_DENIED", f"git 选项不允许：{arg}")
    subcommand = _git_subcommand(args)
    if subcommand is None or subcommand in DENIED_GIT_SUBCOMMANDS:
        raise SandboxError(
            "WORKSPACE_COMMAND_DENIED",
            f"git 子命令不允许：{subcommand or '（空）'}",
        )


def check_argv(argv: list[str]) -> str:
    if not argv:
        raise SandboxError("WORKSPACE_COMMAND_DENIED", "argv 不能为空")
    if len(argv) > MAX_ARGV_LENGTH:
        raise SandboxError("WORKSPACE_COMMAND_DENIED", f"参数过多（> {MAX_ARGV_LENGTH}）")

    program = argv[0]
    name = Path(program).name
    if name not in ALLOWED_COMMANDS:
        raise SandboxError(
            "WORKSPACE_COMMAND_DENIED",
            f"命令不在白名单：{name}",
        )
    if os.sep in program:
        # 禁止用路径绕过白名单（例如 /usr/bin/python 是允许的，但 ./git 这种自己放的可执行文件不行）
        resolved = Path(program).resolve()
        trusted = shutil.which(name)
        if trusted is None or resolved != Path(trusted).resolve():
            raise SandboxError("WORKSPACE_COMMAND_DENIED", f"只能使用系统安装的 {name}")

    for arg in argv[1:]:
        if "\x00" in arg:
            raise SandboxError("WORKSPACE_COMMAND_DENIED", "参数含非法字符")
        if len(arg) > 8000:
            raise SandboxError("WORKSPACE_COMMAND_DENIED", "单个参数过长")
        if _looks_like_relative_traversal(arg):
            raise SandboxError("WORKSPACE_PATH_ESCAPE", f"参数包含越界路径：{arg}")
        if arg.startswith("/"):
            resolved = Path(arg).resolve()
            if not _is_inside(resolved, WORKSPACE_ROOT) and resolved != WORKSPACE_ROOT:
                raise SandboxError("WORKSPACE_PATH_ESCAPE", f"参数指向工作区之外：{arg}")

    if name == "git":
        _check_git(argv[1:])
    return name


def check_env(env: dict[str, str] | None) -> dict[str, str]:
    if not env:
        return {}
    if len(env) > MAX_ENV_ENTRIES:
        raise SandboxError("WORKSPACE_COMMAND_DENIED", "环境变量过多")
    cleaned: dict[str, str] = {}
    for key, value in env.items():
        if key not in ALLOWED_ENV_KEYS:
            raise SandboxError("WORKSPACE_COMMAND_DENIED", f"环境变量不允许透传：{key}")
        if not isinstance(value, str) or len(value) > 512:
            raise SandboxError("WORKSPACE_COMMAND_DENIED", f"环境变量值非法：{key}")
        cleaned[key] = value
    return cleaned


def _truncate(raw: bytes) -> tuple[str, bool]:
    if len(raw) > MAX_OUTPUT_BYTES:
        raw = raw[:MAX_OUTPUT_BYTES]
        return raw.decode("utf-8", errors="replace") + "\n…（输出已截断）", True
    return raw.decode("utf-8", errors="replace"), False


def run_command(
    *,
    cwd: str,
    argv: list[str],
    timeout_seconds: int = 30,
    env: dict[str, str] | None = None,
) -> ExecResult:
    workdir = resolve_cwd(cwd)
    program = check_argv(argv)
    safe_env = check_env(env)

    timeout = max(MIN_TIMEOUT_SECONDS, min(int(timeout_seconds), MAX_TIMEOUT_SECONDS))
    child_env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": "/home/sandbox",
        "LANG": "C.UTF-8",
        "GIT_TERMINAL_PROMPT": "0",
        **safe_env,
    }

    started = time.monotonic()
    timed_out = False
    try:
        completed = subprocess.run(  # noqa: S603 - argv 已过白名单与路径校验，且 shell=False
            [program, *argv[1:]],
            cwd=str(workdir),
            env=child_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        stdout_raw, stderr_raw, code = completed.stdout, completed.stderr, completed.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        stdout_raw = exc.stdout or b""
        stderr_raw = (exc.stderr or b"") + f"\n（执行超时：{timeout}s，进程已被终止）".encode()
        code = 124

    stdout, out_truncated = _truncate(stdout_raw)
    stderr, err_truncated = _truncate(stderr_raw)
    return ExecResult(
        exit_code=code,
        stdout=stdout,
        stderr=stderr,
        duration_ms=int((time.monotonic() - started) * 1000),
        truncated=out_truncated or err_truncated,
        timed_out=timed_out,
    )
