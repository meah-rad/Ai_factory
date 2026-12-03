"""沙箱服务：唯一的职责是「在工作区里安全地执行一条命令」。

它不连数据库、不读平台配置，只认 `SANDBOX_TOKEN` 与 `WORKSPACE_ROOT` 两个环境变量。
backend 通过 `http://sandbox:8100/exec` 调用它 —— 这是平台与 Agent 代码之间唯一的执行边界。
"""

from __future__ import annotations

import hmac
import os
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.executor import (
    ALLOWED_COMMANDS,
    MAX_TIMEOUT_SECONDS,
    WORKSPACE_ROOT,
    SandboxError,
    run_command,
)

SANDBOX_TOKEN = os.environ.get("SANDBOX_TOKEN", "")

app = FastAPI(
    title="AI Software Factory Sandbox",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


class ExecRequest(BaseModel):
    cwd: str = Field(min_length=1, max_length=1024)
    argv: list[str] = Field(min_length=1, max_length=64)
    timeout_seconds: int = Field(default=30, ge=1, le=MAX_TIMEOUT_SECONDS)
    env: dict[str, str] | None = None


class ExecResponse(BaseModel):
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    truncated: bool
    timed_out: bool


def require_token(x_sandbox_token: Annotated[str | None, Header()] = None) -> None:
    """没配 token 就拒绝服务 —— 宁可不可用，也不要开一个无鉴权的远程执行端口。"""
    if not SANDBOX_TOKEN:
        raise SandboxError("SANDBOX_UNAVAILABLE", "SANDBOX_TOKEN 未配置，拒绝执行", status_code=503)
    if not x_sandbox_token or not hmac.compare_digest(x_sandbox_token, SANDBOX_TOKEN):
        raise SandboxError("SANDBOX_UNAVAILABLE", "sandbox token 不正确", status_code=401)


@app.exception_handler(SandboxError)
async def handle_sandbox_error(_: Request, exc: SandboxError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": exc.code, "message": exc.message, "details": {}}},
    )


@app.get("/health")
async def health() -> dict[str, object]:
    return {
        "status": "ok" if SANDBOX_TOKEN else "unconfigured",
        "root": str(WORKSPACE_ROOT),
        "root_writable": os.access(WORKSPACE_ROOT, os.W_OK),
        "allowlisted_commands": len(ALLOWED_COMMANDS),
    }


@app.post("/exec", response_model=ExecResponse, dependencies=[Depends(require_token)])
async def exec_command(payload: ExecRequest) -> ExecResponse:
    result = run_command(
        cwd=payload.cwd,
        argv=payload.argv,
        timeout_seconds=payload.timeout_seconds,
        env=payload.env,
    )
    return ExecResponse(
        exit_code=result.exit_code,
        stdout=result.stdout,
        stderr=result.stderr,
        duration_ms=result.duration_ms,
        truncated=result.truncated,
        timed_out=result.timed_out,
    )
