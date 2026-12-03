"""统一错误处理（API_CONVENTIONS.md §3.3）。

所有错误响应形状统一：

    {"error": {"code": "...", "message": "...", "details": {...}, "request_id": "req_..."}}

规则：
- 业务异常抛 AppError 子类，禁止在 api 层手搓 JSONResponse 报错。
- message 面向用户，不得含堆栈 / SQL / 密钥。
- 未捕获异常统一 500 INTERNAL_ERROR，堆栈只进日志。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger, request_id_ctx

logger = get_logger(__name__)


class AppError(Exception):
    """业务异常基类。子类只需覆盖 code / status_code / default_message。"""

    code: str = "INTERNAL_ERROR"
    status_code: int = 500
    default_message: str = "服务器内部错误"

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message or self.default_message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)


# ------------------------------ 通用错误 ------------------------------
# 各模块的具体错误码在各自 service 层定义，见 API_CONVENTIONS.md §8 错误码表。


class ValidationFailed(AppError):
    code = "VALIDATION_FAILED"
    status_code = 422
    default_message = "请求参数不合法"


class LocaleUnsupported(AppError):
    """语言不在注册表（m01_locales）中，或已停用（ADR-015）。

    语义是「不支持这种语言」，不是「这个字段格式错」，因此独立于 VALIDATION_FAILED。
    """

    code = "LOCALE_UNSUPPORTED"
    status_code = 422
    default_message = "Unsupported locale: the requested language is not enabled on this platform"


class Unauthenticated(AppError):
    code = "UNAUTHENTICATED"
    status_code = 401
    default_message = "未登录或登录已过期"


class Forbidden(AppError):
    code = "FORBIDDEN"
    status_code = 403
    default_message = "没有权限执行该操作"


class NotFound(AppError):
    code = "NOT_FOUND"
    status_code = 404
    default_message = "资源不存在"


class Conflict(AppError):
    code = "CONFLICT"
    status_code = 409
    default_message = "资源状态冲突"


class DependencyUnavailable(AppError):
    code = "DEPENDENCY_UNAVAILABLE"
    status_code = 503
    default_message = "依赖服务不可用"


# ------------------------------ M01 认证与团队 ------------------------------
# 与 API_CONVENTIONS.md §8 一一对应；新增码必须同时登记到那张表和三份词典。


class AuthInvalidCredentials(AppError):
    code = "AUTH_INVALID_CREDENTIALS"
    status_code = 401
    default_message = "邮箱或密码不正确"


class AuthTokenExpired(AppError):
    code = "AUTH_TOKEN_EXPIRED"
    status_code = 401
    default_message = "登录已过期，请重新登录"


class AuthRefreshRevoked(AppError):
    code = "AUTH_REFRESH_REVOKED"
    status_code = 401
    default_message = "会话已失效，请重新登录"


class AuthEmailTaken(AppError):
    code = "AUTH_EMAIL_TAKEN"
    status_code = 409
    default_message = "该邮箱已注册"


class AuthRateLimited(AppError):
    """登录失败次数超限。details 带 retry_after_seconds，并在响应头回带 Retry-After。"""

    code = "RATE_LIMITED"
    status_code = 429
    default_message = "尝试过于频繁，请稍后再试"


class TeamMemberExists(AppError):
    code = "TEAM_MEMBER_EXISTS"
    status_code = 409
    default_message = "该用户已是团队成员"


class TeamRoleInsufficient(AppError):
    code = "TEAM_ROLE_INSUFFICIENT"
    status_code = 403
    default_message = "当前角色无权执行该操作"


# ------------------------------ 装配 ------------------------------

_ENVELOPE_KEYS = ("code", "message", "details", "request_id")


def _envelope(
    *,
    code: str,
    message: str,
    status_code: int,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
                "request_id": request_id_ctx.get(),
            }
        },
        headers=headers,
    )


def _headers_for(exc: AppError) -> dict[str, str] | None:
    """把 details 里客户端需要的协议头带出来（目前只有 429 的 Retry-After）。"""
    retry_after = exc.details.get("retry_after_seconds")
    if exc.status_code == 429 and isinstance(retry_after, int) and retry_after > 0:
        return {"Retry-After": str(retry_after)}
    return None


_HTTP_STATUS_TO_CODE = {
    400: "VALIDATION_FAILED",
    401: "UNAUTHENTICATED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    422: "VALIDATION_FAILED",
    429: "RATE_LIMITED",
    500: "INTERNAL_ERROR",
    503: "DEPENDENCY_UNAVAILABLE",
}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        logger.warning(
            "app_error",
            extra={
                "code": exc.code,
                "status": exc.status_code,
                "path": request.url.path,
            },
        )
        return _envelope(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            details=exc.details,
            headers=_headers_for(exc),
        )

    @app.exception_handler(RequestValidationError)
    async def _handle_validation(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        logger.info("validation_failed", extra={"path": request.url.path})
        return _envelope(
            code="VALIDATION_FAILED",
            message="请求参数不合法",
            status_code=422,
            details={"errors": exc.errors()[:10]},
        )

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = _HTTP_STATUS_TO_CODE.get(exc.status_code, "INTERNAL_ERROR")
        return _envelope(
            code=code,
            message=str(exc.detail),
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # 堆栈只进日志，绝不返回给客户端
        logger.exception(
            "unhandled_exception", extra={"path": request.url.path}
        )
        return _envelope(
            code="INTERNAL_ERROR",
            message="服务器内部错误",
            status_code=500,
        )
