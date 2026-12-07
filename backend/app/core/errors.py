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


class TeamRequired(AppError):
    """没有可用团队：既没加入任何团队，也没有通过 X-Team-Id 指定。"""

    code = "TEAM_REQUIRED"
    status_code = 409
    default_message = "请先创建或加入一个团队"


class ProjectNotFound(AppError):
    code = "PROJECT_NOT_FOUND"
    status_code = 404
    default_message = "项目不存在"


class ProjectSlugTaken(AppError):
    code = "PROJECT_SLUG_TAKEN"
    status_code = 409
    default_message = "该团队下已存在同名项目标识"


class ProjectArchived(AppError):
    code = "PROJECT_ARCHIVED"
    status_code = 409
    default_message = "项目已归档，只能查看或恢复"


# ------------------------------ M06 工作区（Day 5）-----------------------------
class SandboxUnavailable(AppError):
    """沙箱不可达或拒绝服务。绝不降级为本地执行（ADR-019）。"""

    code = "SANDBOX_UNAVAILABLE"
    status_code = 503
    default_message = "执行沙箱不可用，请稍后重试"


class WorkspacePathEscape(AppError):
    """路径越出项目工作区：`..`、工作区外的绝对路径、符号链接逃逸。"""

    code = "WORKSPACE_PATH_ESCAPE"
    status_code = 400
    default_message = "路径超出项目工作区范围"


class WorkspaceFileTooLarge(AppError):
    code = "WORKSPACE_FILE_TOO_LARGE"
    status_code = 413
    default_message = "文件超过工作区大小上限"


class WorkspaceCommandDenied(AppError):
    code = "WORKSPACE_COMMAND_DENIED"
    status_code = 403
    default_message = "该命令不在沙箱白名单内"


class WorkspaceFileNotFound(AppError):
    code = "WORKSPACE_FILE_NOT_FOUND"
    status_code = 404
    default_message = "工作区内不存在该文件"


class WorkspaceBinaryFile(AppError):
    """二进制文件不给文本读接口，避免把图片/压缩包塞进模型上下文。"""

    code = "WORKSPACE_BINARY_FILE"
    status_code = 415
    default_message = "二进制文件不能按文本读取"


# ------------------------------ M04：模型接入 ------------------------------


class ModelProviderNotFound(AppError):
    code = "MODEL_PROVIDER_NOT_FOUND"
    status_code = 404
    default_message = "模型供应商不存在"


class ModelProviderNameExists(AppError):
    code = "MODEL_PROVIDER_NAME_EXISTS"
    status_code = 409
    default_message = "同名模型供应商已存在"


class ModelProviderDisabled(AppError):
    code = "MODEL_PROVIDER_DISABLED"
    status_code = 409
    default_message = "模型供应商已停用"


class ModelProviderError(AppError):
    """上游供应商报错。`details` 带 `upstream_status`/`upstream_code` 便于排障。

    注意：**平台自身的 5xx 与上游的 5xx 必须能区分**，否则 Day 24 的可视化
    无法回答「是模型挂了还是平台挂了」。
    """

    code = "MODEL_PROVIDER_ERROR"
    status_code = 502
    default_message = "模型供应商返回错误"


# ------------------------------ M03 Agent（Day 7） ------------------------------


class AgentNotFound(AppError):
    code = "AGENT_NOT_FOUND"
    status_code = 404
    default_message = "Agent 不存在"


class AgentNameExists(AppError):
    code = "AGENT_NAME_EXISTS"
    status_code = 409
    default_message = "同名 Agent 已存在"


class AgentDisabled(AppError):
    """与「供应商停用」分开：Agent 停用是团队的显式意图，不该被当成配置错误。"""

    code = "AGENT_DISABLED"
    status_code = 409
    default_message = "该 Agent 已停用"


class AgentProviderMissing(AppError):
    """供应商被删除后 Agent 仍在（外键 SET NULL），运行必须给出明确原因而不是 500。"""

    code = "AGENT_PROVIDER_MISSING"
    status_code = 409
    default_message = "该 Agent 未绑定可用的模型供应商"


class AgentOutputInvalid(AppError):
    code = "AGENT_OUTPUT_INVALID"
    status_code = 422
    default_message = "模型输出不符合该 Agent 的结构化约束"


# ------------------------------ M03 工具调用（Day 11） ------------------------------


class AgentToolUnknown(AppError):
    """Agent 版本里写了平台没注册的工具：是配置错误，不该等到执行时才报。"""

    code = "AGENT_TOOL_UNKNOWN"
    status_code = 422
    default_message = "Agent 配置了不存在的工具"


class AgentProjectRequired(AppError):
    """工具只能作用于某个项目工作区；没带 project_id 时工具无从下手。"""

    code = "AGENT_PROJECT_REQUIRED"
    status_code = 422
    default_message = "使用工具的 Agent 必须在项目上下文中运行"


class AgentStepsExceeded(AppError):
    """步数预算用尽：这是刻意的硬上限，防止模型在工具循环里无限烧钱。"""

    code = "AGENT_STEPS_EXCEEDED"
    status_code = 422
    default_message = "Agent 的工具调用步数超过上限"


# ------------------------------ M03 开发流水线（Day 12） ------------------------------


class DevRunNotFound(AppError):
    code = "DEV_RUN_NOT_FOUND"
    status_code = 404
    default_message = "开发流水线运行不存在"


class DevAgentMissing(AppError):
    """缺角色或选中的 Agent 被停用：在扣费前拒绝，别让一次运行跑一半才失败。"""

    code = "DEV_AGENT_MISSING"
    status_code = 422
    default_message = "开发流水线需要的 Agent 不可用"


class DevRunActive(AppError):
    """同一项目同时只允许一个开发运行，避免两个 Agent 在同一工作区互相覆盖。"""

    code = "DEV_RUN_ACTIVE"
    status_code = 409
    default_message = "该项目已有正在运行的开发流水线"


class DevRunNotCancellable(AppError):
    code = "DEV_RUN_NOT_CANCELLABLE"
    status_code = 409
    default_message = "该开发流水线已经结束，无法取消"


# ------------------------------ M07 测试中心（Day 14） ------------------------------


class TestRunNotFound(AppError):
    code = "TEST_RUN_NOT_FOUND"
    status_code = 404
    default_message = "测试运行不存在"


# ------------------------------ M03 流水线（Day 8） ------------------------------


class GraphNotFound(AppError):
    code = "GRAPH_NOT_FOUND"
    status_code = 404
    default_message = "任务图不存在"


class GraphInvalidState(AppError):
    """暂停只作用于 running/pending，取消只作用于未结束的图 —— 否则说明调用方状态错乱。"""

    code = "GRAPH_INVALID_STATE"
    status_code = 409
    default_message = "任务图当前状态不允许该操作"


class GraphRoleMissing(AppError):
    code = "GRAPH_ROLE_MISSING"
    status_code = 409
    default_message = "团队缺少该角色可用的 Agent"


class GraphInterrupted(AppError):
    """进程重启留下的 running 任务图。V1.0 不续跑，但必须让人知道是被中断的。"""

    code = "GRAPH_INTERRUPTED"
    status_code = 409
    default_message = "任务图因后端重启而中断，请重新发起"


# ------------------------------ M05 Skill 中心（Day 10） ------------------------------


class SkillNotFound(AppError):
    code = "SKILL_NOT_FOUND"
    status_code = 404
    default_message = "Skill 不存在"


class SkillManifestInvalid(AppError):
    """SKILL.md 本身不合法（front-matter 缺失、字段类型错、超长等）。"""

    code = "SKILL_MANIFEST_INVALID"
    status_code = 422
    default_message = "SKILL.md 不符合规范"


class SkillVersionConflict(AppError):
    """版本不可变：同名导入、同内容重复发布、semver 复用都落在这里。"""

    code = "SKILL_VERSION_CONFLICT"
    status_code = 409
    default_message = "Skill 版本冲突"


class SkillPromptTooLarge(AppError):
    """绑定的 Skill 正文总量超过注入上限，避免把上下文窗口吃光。"""

    code = "SKILL_PROMPT_TOO_LARGE"
    status_code = 422
    default_message = "绑定的 Skill 内容超过注入上限"


class SkillUnavailable(AppError):
    """Agent 绑定的 slug 在本团队已不存在：执行时 fail-closed，不静默跳过。"""

    code = "SKILL_UNAVAILABLE"
    status_code = 409
    default_message = "Agent 绑定的 Skill 不可用"



class BuildNotFound(AppError):
    """构建记录不存在，或不属于当前团队。"""

    code = "BUILD_NOT_FOUND"
    status_code = 404
    default_message = "构建记录不存在"


class BuildActive(AppError):
    """同一项目同时只允许一个 pending/building 构建，避免并发改写工作区。"""

    code = "BUILD_ACTIVE"
    status_code = 409
    default_message = "该项目已有构建在进行中，请稍后再试"


class BuilderUnavailable(AppError):
    """builder 服务不可达：构建器没起来或网络不通，属于依赖故障。"""

    code = "BUILDER_UNAVAILABLE"
    status_code = 503
    default_message = "构建服务不可用，请检查 builder 容器"


class DeployTargetNotFound(AppError):
    """项目尚未配置部署目标。"""

    code = "DEPLOY_TARGET_NOT_FOUND"
    status_code = 404
    default_message = "该项目还没有部署目标"


class DeployTargetConflict(AppError):
    """同一个项目只能有一个部署目标；域名也不能被其他项目占用。"""

    code = "DEPLOY_TARGET_CONFLICT"
    status_code = 409
    default_message = "部署目标冲突：项目已有目标，或域名已被其他项目占用"


class DeploymentNotFound(AppError):
    """部署记录不存在，或不属于当前团队。"""

    code = "DEPLOYMENT_NOT_FOUND"
    status_code = 404
    default_message = "部署记录不存在"


class DeployImageMissing(AppError):
    """要部署的镜像不存在：没构建过，或构建未成功。"""

    code = "DEPLOY_IMAGE_MISSING"
    status_code = 422
    default_message = "要部署的镜像不存在或尚未构建成功"


class DeployActive(AppError):
    """同一项目同时只允许一个 pending/deploying 部署。"""

    code = "DEPLOY_ACTIVE"
    status_code = 409
    default_message = "该项目已有部署在进行中，请稍后再试"


class DeployUnavailable(AppError):
    """builder 服务不可达，部署无法执行。"""

    code = "DEPLOY_UNAVAILABLE"
    status_code = 503
    default_message = "部署服务不可用，请检查 builder 容器"


class ContainerNotFound(AppError):
    """部署记录还在，但对应容器已被删除/重建。"""

    code = "CONTAINER_NOT_FOUND"
    status_code = 404
    default_message = "容器不存在或已被删除"


# ------------------------------ M12 完整生产流水线（Day 19） ------------------------------


class ProductionRunNotFound(AppError):
    code = "PRODUCTION_RUN_NOT_FOUND"
    status_code = 404
    default_message = "生产记录不存在"


class ProductionRunActive(AppError):
    """同一项目同时只允许一条生产流水线，避免两个 Coder 抢同一个工作区。"""

    code = "PRODUCTION_RUN_ACTIVE"
    status_code = 409
    default_message = "该项目已有生产流水线在运行，请等待完成或取消"


class ProductionRunNotCancellable(AppError):
    code = "PRODUCTION_RUN_NOT_CANCELLABLE"
    status_code = 409
    default_message = "当前生产记录不能执行该操作"


class ProductionStageFailed(AppError):
    """某一段失败；code 会细化到 PRODUCTION_*_FAILED 便于前端和验收脚本断言。"""

    code = "PRODUCTION_STAGE_FAILED"
    status_code = 422
    default_message = "生产流水线的某个阶段失败"


class ProductionTimeout(AppError):
    code = "PRODUCTION_TIMEOUT"
    status_code = 504
    default_message = "生产流水线阶段超时"


class AnalyticsRangeInvalid(AppError):
    """使用分析只支持固定的几个时间窗口。"""

    code = "ANALYTICS_RANGE_INVALID"
    status_code = 422
    default_message = "时间范围不合法，只支持 24h / 7d / 30d"


# ------------------------------ M10 模板（Day 22）-----------------------------
class TemplateNotFound(AppError):
    """模板不存在，或不属于当前团队。"""

    code = "TEMPLATE_NOT_FOUND"
    status_code = 404
    default_message = "模板不存在"


# ------------------------------ M10 应用市场（Day 23）-------------------------
class MarketAppNotFound(AppError):
    """市场条目不存在、已下架，或对当前用户不可见。"""

    code = "MARKET_APP_NOT_FOUND"
    status_code = 404
    default_message = "应用不存在或已下架"


# ------------------------------ 装配 ------------------------------
_ENVELOPE_KEYS = ("code", "message", "details", "request_id")


def _clean_validation_errors(exc: RequestValidationError) -> list[dict[str, Any]]:
    """把 pydantic 的错误压成可 JSON 序列化的最小结构。

    为什么不能直接返回 `exc.errors()`：当字段校验器自己 `raise ValueError(...)` 时，
    pydantic 会把**异常对象**放进 `ctx.error`，JSONResponse 序列化时抛 TypeError，
    于是本该 422 的请求变成 500（Day 4 实测：未知 tech_stack 键 → 500）。
    `input` 也可能包含不可序列化的对象，一并丢弃 —— 客户端只需要知道哪个字段错了。
    """
    cleaned: list[dict[str, Any]] = []
    for err in exc.errors()[:10]:
        cleaned.append(
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "type": str(err.get("type", "")),
                "msg": str(err.get("msg", "")),
            }
        )
    return cleaned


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
            details={"errors": _clean_validation_errors(exc)},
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
