"""backend → sandbox 的唯一通道。

为什么单列一个客户端而不是在 service 里直接 `httpx`：
1. **不许本地降级**：沙箱挂了就抛 `SANDBOX_UNAVAILABLE`，任何一处图省事写成
   `except: subprocess.run(...)` 都会让 Agent 代码重新拿到 backend 的全部权限。
2. 令牌只从这里出去，service 层永远看不到 `SANDBOX_TOKEN`。
3. 沙箱的错误码（`WORKSPACE_*` / `SANDBOX_*`）在这里翻译成平台错误，
   service 层只需按平台语义处理。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from app.core.errors import (
    SandboxUnavailable,
    WorkspaceCommandDenied,
    WorkspacePathEscape,
)
from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ExecResult:
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    truncated: bool
    timed_out: bool

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


class SandboxClient:
    def __init__(self, *, base_url: str, token: str, timeout_seconds: float) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"X-Sandbox-Token": token},
            timeout=httpx.Timeout(connect=5.0, read=timeout_seconds, write=30.0, pool=5.0),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def exec(
        self,
        *,
        cwd: str,
        argv: list[str],
        timeout_seconds: int = 30,
        env: dict[str, str] | None = None,
    ) -> ExecResult:
        payload = {
            "cwd": cwd,
            "argv": argv,
            "timeout_seconds": timeout_seconds,
            "env": env or {},
        }
        try:
            response = await self._client.post("/exec", json=payload)
        except httpx.TimeoutException as exc:
            # 沙箱自己会给命令设超时；走到这里说明沙箱进程本身卡住了。
            logger.warning("sandbox timeout", extra={"cwd": cwd, "argv0": argv[:1]})
            raise SandboxUnavailable("执行沙箱响应超时") from exc
        except httpx.HTTPError as exc:
            logger.warning("sandbox unreachable", extra={"error": str(exc)})
            raise SandboxUnavailable() from exc

        if response.status_code == 200:
            body = response.json()
            return ExecResult(
                exit_code=int(body["exit_code"]),
                stdout=str(body.get("stdout", "")),
                stderr=str(body.get("stderr", "")),
                duration_ms=int(body.get("duration_ms", 0)),
                truncated=bool(body.get("truncated", False)),
                timed_out=bool(body.get("timed_out", False)),
            )

        raise self._translate(response)

    @staticmethod
    def _translate(response: httpx.Response) -> Exception:
        try:
            error: dict[str, Any] = response.json().get("error", {})
        except ValueError:
            error = {}
        code = str(error.get("code", ""))
        message = str(error.get("message", "")) or f"沙箱返回 HTTP {response.status_code}"
        if code == "WORKSPACE_PATH_ESCAPE":
            return WorkspacePathEscape(message)
        if code == "WORKSPACE_COMMAND_DENIED":
            return WorkspaceCommandDenied(message)
        # 401（令牌不对）与 503（令牌未配置）都按「沙箱不可用」处理：
        # 这是部署配置问题，不该让调用方以为是自己的请求错。
        return SandboxUnavailable(message, details={"sandbox_status": response.status_code})


_client: SandboxClient | None = None


def get_sandbox_client() -> SandboxClient:
    global _client
    if _client is None:
        from app.core.config import get_settings

        settings = get_settings()
        _client = SandboxClient(
            base_url=settings.sandbox_url,
            token=settings.sandbox_token,
            timeout_seconds=settings.sandbox_request_timeout_seconds,
        )
    return _client


async def close_sandbox_client() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


async def run_command(
    *,
    cwd: str,
    argv: list[str],
    timeout_seconds: int = 30,
    env: dict[str, str] | None = None,
) -> ExecResult:
    return await get_sandbox_client().exec(
        cwd=cwd, argv=argv, timeout_seconds=timeout_seconds, env=env
    )
