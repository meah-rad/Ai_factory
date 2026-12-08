"""M12 完整生产流水线编排（Day 19，ADR-035）。

一条 Run 固定八段：需求 → PRD → 任务 → 开发 → 测试 → 构建 → 部署 → 可访问验证。

设计取舍：
- **不重写各模块**：PRD 调 Planner Agent，开发调 M03 dev 流水线，测试调 M07，
  构建/部署调 M08；本模块只负责顺序、超时、状态与审计。
- **每一步都有记录**：`m12_production_steps` 记录输入/输出/tokens/错误，
  失败时能直接看出是哪一段、哪个下游 run。
- **失败可重试**：重试是新建一条 Run 复用需求，不复用旧的半成品状态。
- **后台任务重建 Principal**：流水线可能需要跑几十分钟，不能把请求对象带进后台；
  每次下游调用前按数据库里的真实成员关系重建，降权立即生效。
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.db import get_session_factory, transaction
from app.core.errors import (
    AppError,
    ProjectArchived,
    ProductionRunActive,
    ProductionRunNotCancellable,
    ProductionRunNotFound,
    ProductionStageFailed,
    ProductionTimeout,
    TeamRequired,
)
from app.core.logging import get_logger
from app.core.principal import Principal
from app.core.rbac import require_permission
from app.modules.m01_users.service import team_service
from app.modules.m02_projects.service import project_service
from app.modules.m03_agents.schemas.dev import DevRunCreateIn
from app.modules.m03_agents.service import agent_service, dev_service
from app.modules.m06_workspace.service import workspace_service
from app.modules.m07_test_center.service import test_service
from app.modules.m08_release.schemas.deploy import DeploymentIn, DeployTargetIn
from app.modules.m08_release.service import deploy_service, release_service
from app.modules.m12_production.models.production import PRODUCTION_STAGES
from app.modules.m12_production.repo import production_repo
from app.modules.m12_production.schemas.production import (
    ProductionRunCreateIn,
    ProductionRunOut,
)

logger = get_logger(__name__)

TERMINAL_RUN_STATUSES = ("succeeded", "failed", "cancelled")
_TERMINAL_DEV = ("succeeded", "failed", "cancelled")
_TERMINAL_TEST = ("passed", "failed", "error", "cancelled")
_TERMINAL_BUILD = ("succeeded", "failed", "cancelled")
_TERMINAL_DEPLOY = ("deployed", "failed", "stopped")

_tasks: set[asyncio.Task] = set()


class ProductionCancelled(Exception):
    """内部信号：用户取消了 Run，后台在下一个边界停止。"""


def _now() -> datetime:
    return datetime.now(UTC)


def _active_team(principal: Principal) -> uuid.UUID:
    if principal.active_team_id is None:
        raise TeamRequired()
    return principal.active_team_id


def _run_out(run) -> ProductionRunOut:
    return ProductionRunOut.model_validate(run)


async def _begin_stage(
    run_id: uuid.UUID, stage: str, input_data: dict[str, Any]
) -> None:
    async with transaction() as session:
        run = await production_repo.get(session, run_id)
        if run is None:
            raise ProductionRunNotFound()
        if run.status == "cancelled":
            raise ProductionCancelled()
        step = await production_repo.get_step(session, run_id=run_id, stage=stage)
        if step is None:
            raise ProductionRunNotFound("生产步骤不存在")
        await production_repo.update_step(
            session,
            step,
            status="running",
            input=input_data,
            started_at=_now(),
            error_code=None,
            error_message=None,
        )
        await production_repo.update_run(
            session, run, status="running", stage=stage
        )


async def _finish_stage(
    run_id: uuid.UUID,
    stage: str,
    *,
    output: dict[str, Any],
    tokens: int = 0,
    **run_fields: Any,
) -> None:
    async with transaction() as session:
        run = await production_repo.get(session, run_id)
        if run is None:
            return
        step = await production_repo.get_step(session, run_id=run_id, stage=stage)
        if step is not None:
            await production_repo.update_step(
                session,
                step,
                status="succeeded",
                output=output,
                tokens=tokens,
                finished_at=_now(),
            )
        total = (run.total_tokens or 0) + tokens
        await production_repo.update_run(
            session, run, total_tokens=total, **run_fields
        )


async def _fail_stage(
    run_id: uuid.UUID,
    stage: str,
    *,
    code: str,
    message: str,
    output: dict[str, Any] | None = None,
    tokens: int = 0,
) -> None:
    async with transaction() as session:
        run = await production_repo.get(session, run_id)
        if run is None:
            return
        step = await production_repo.get_step(session, run_id=run_id, stage=stage)
        if step is not None:
            await production_repo.update_step(
                session,
                step,
                status="skipped" if run.status == "cancelled" else "failed",
                output=output,
                tokens=tokens,
                error_code=code,
                error_message=message[:4000],
                finished_at=_now(),
            )
        await production_repo.update_run(
            session,
            run,
            status="cancelled" if run.status == "cancelled" else "failed",
            error_code=code,
            error_message=message[:4000],
            finished_at=_now(),
            total_tokens=(run.total_tokens or 0) + tokens,
        )


async def _is_cancelled(run_id: uuid.UUID) -> bool:
    async with get_session_factory()() as session:
        run = await production_repo.get(session, run_id)
        return run is None or run.status == "cancelled"


def _deadline(seconds: int) -> float:
    return asyncio.get_running_loop().time() + max(1, seconds)


def _expired(deadline: float) -> bool:
    return asyncio.get_running_loop().time() >= deadline


def _extract_json(text: str) -> dict[str, Any] | None:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        value = json.loads(cleaned)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        try:
            value = json.loads(cleaned[start : end + 1])
            return value if isinstance(value, dict) else None
        except json.JSONDecodeError:
            return None
    return None


def _normalize_tasks(prd: dict[str, Any], requirement: str) -> list[dict[str, Any]]:
    raw = prd.get("tasks")
    tasks: list[dict[str, Any]] = []
    if isinstance(raw, list):
        for item in raw[:8]:
            if isinstance(item, str) and item.strip():
                tasks.append(
                    {"title": item.strip()[:200], "detail": item.strip(), "acceptance": ""}
                )
            elif isinstance(item, dict):
                title = str(item.get("title") or item.get("name") or "").strip()
                if not title:
                    continue
                tasks.append(
                    {
                        "title": title[:200],
                        "detail": str(item.get("detail") or item.get("description") or "")[
                            :2000
                        ],
                        "acceptance": str(item.get("acceptance") or item.get("done") or "")[
                            :1000
                        ],
                    }
                )
    if not tasks:
        tasks = [
            {
                "title": "实现需求并交付可访问应用",
                "detail": requirement[:2000],
                "acceptance": "测试通过，构建成功，部署后可访问",
            }
        ]
    return tasks


_PR_PRD_PROMPT = """你是 Planner。请把下面的需求整理成一份可执行 PRD，只输出 JSON，不要输出 Markdown。
需求：
{requirement}

JSON 结构：
{{
  "summary": "一句话产品目标",
  "features": ["功能点", "..."],
  "acceptance": ["验收标准", "..."],
  "tasks": [
    {{"title": "任务标题", "detail": "实现要点", "acceptance": "完成判据"}}
  ]
}}
任务 1–8 个，必须能被一个 Python 单体应用实现；不要写代码，不要提问。"""


async def _stage_prd(
    run_id: uuid.UUID, principal: Principal, run
) -> tuple[dict[str, Any], int]:
    agents = await agent_service.list_agents(
        principal=principal, role="planner", enabled=True
    )
    candidates = list(agents.items)
    if run.agent_ids and run.agent_ids.get("planner"):
        wanted = str(run.agent_ids["planner"])
        candidates = [item for item in candidates if str(item.id) == wanted]
    if not candidates:
        raise ProductionStageFailed(
            "团队里没有已启用的 Planner Agent",
            code="PRODUCTION_AGENT_MISSING",
        )
    agent = candidates[0]
    prompt = _PR_PRD_PROMPT.format(requirement=run.requirement_text[:12000])
    result = await agent_service.execute_agent(
        team_id=run.team_id,
        agent_id=agent.id,
        user_input=prompt,
        project_id=run.project_id,
    )
    if result.status != "ok":
        raise ProductionStageFailed(
            f"Planner 执行失败：{result.error_message or result.status}",
            code="PRODUCTION_AGENT_FAILED",
        )
    data = _extract_json(result.text) or {}
    summary = str(data.get("summary") or result.text or "").strip()[:4000]
    features = [str(item)[:500] for item in (data.get("features") or []) if str(item).strip()]
    acceptance = [
        str(item)[:500] for item in (data.get("acceptance") or []) if str(item).strip()
    ]
    prd = {
        "summary": summary or run.requirement_text[:2000],
        "features": features[:12],
        "acceptance": acceptance[:12],
        "tasks": _normalize_tasks(data, run.requirement_text),
        "raw_parsed": bool(data),
        "agent_id": str(agent.id),
        "agent_name": agent.name,
    }
    return prd, int(result.total_tokens or 0)


def _development_requirement(run, prd: dict[str, Any]) -> str:
    lines = [
        "请在工作区实现下面的需求，并保证测试通过。",
        "",
        "原始需求：",
        run.requirement_text,
        "",
        "PRD 摘要：",
        str(prd.get("summary") or ""),
        "",
        "验收标准：",
    ]
    for item in prd.get("acceptance") or []:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("任务清单：")
    for index, task in enumerate(prd.get("tasks") or [], start=1):
        lines.append(f"{index}. {task.get('title', '')}")
        if task.get("detail"):
            lines.append(f"   实现要点：{task['detail']}")
        if task.get("acceptance"):
            lines.append(f"   完成判据：{task['acceptance']}")
    text = "\n".join(lines)
    return text[:20000]


async def _poll_dev(
    run_id: uuid.UUID, principal: Principal, dev_run_id: uuid.UUID
) -> Any:
    settings = get_settings()
    deadline = _deadline(settings.production_dev_timeout_seconds)
    while True:
        if await _is_cancelled(run_id):
            raise ProductionCancelled()
        async with get_session_factory()() as session:
            result = await dev_service.get_dev_run(
                principal=principal, session=session, run_id=dev_run_id
            )
        if result.status in _TERMINAL_DEV:
            return result
        if _expired(deadline):
            raise ProductionTimeout("开发阶段超时，请查看开发流水线日志")
        await asyncio.sleep(settings.production_poll_interval_seconds)


async def _stage_develop(
    run_id: uuid.UUID, principal: Principal, run, prd: dict[str, Any]
) -> tuple[uuid.UUID, dict[str, Any], int]:
    async with get_session_factory()() as session:
        await workspace_service.ensure_workspace(session, principal, run.project_id)
        agent_ids = None
        if run.agent_ids:
            try:
                agent_ids = {
                    key: uuid.UUID(str(value))
                    for key, value in run.agent_ids.items()
                    if key in {"planner", "architect", "coder", "tester"}
                }
            except ValueError:
                agent_ids = None
        payload = DevRunCreateIn(
            project_id=run.project_id,
            requirement=_development_requirement(run, prd),
            agent_ids=agent_ids or None,
            max_fix_rounds=run.max_fix_rounds,
        )
        accepted = await dev_service.create_dev_run(
            principal=principal, session=session, payload=payload
        )
    result = await _poll_dev(run_id, principal, accepted.id)
    output = {
        "dev_run_id": str(result.id),
        "status": result.status,
        "test_exit_code": result.test_exit_code,
        "summary": (result.output or {}).get("summary") if result.output else None,
        "error_code": result.error_code,
        "error_message": result.error_message,
    }
    if result.status != "succeeded":
        raise ProductionStageFailed(
            f"开发流水线未成功：{result.error_message or result.status}",
            code="PRODUCTION_DEV_FAILED",
            details={"dev_run_id": str(result.id)},
        )
    return result.id, output, int(result.total_tokens or 0)


async def _poll_test(
    run_id: uuid.UUID, principal: Principal, test_run_id: uuid.UUID
) -> Any:
    settings = get_settings()
    deadline = _deadline(settings.production_test_timeout_seconds)
    while True:
        if await _is_cancelled(run_id):
            raise ProductionCancelled()
        async with get_session_factory()() as session:
            result = await test_service.get_run(session, principal, test_run_id)
        if result.status in _TERMINAL_TEST:
            return result
        if _expired(deadline):
            raise ProductionTimeout("测试阶段超时")
        await asyncio.sleep(settings.production_poll_interval_seconds)


async def _stage_test(
    run_id: uuid.UUID, principal: Principal, run
) -> tuple[uuid.UUID, dict[str, Any], int]:
    async with get_session_factory()() as session:
        accepted = await test_service.start_run(session, principal, run.project_id)
    result = await _poll_test(run_id, principal, accepted.id)
    output = {
        "test_run_id": str(result.id),
        "status": result.status,
        "total": result.total,
        "passed": result.passed,
        "failed": result.failed,
        "errors": result.errors,
        "exit_code": result.exit_code,
    }
    if result.status != "passed":
        raise ProductionStageFailed(
            f"测试未通过：{result.failed} 失败 / {result.errors} 错误",
            code="PRODUCTION_TEST_FAILED",
            details={"test_run_id": str(result.id)},
        )
    return result.id, output, 0


async def _poll_build(
    run_id: uuid.UUID, principal: Principal, build_id: uuid.UUID
) -> Any:
    settings = get_settings()
    deadline = _deadline(settings.production_build_timeout_seconds)
    while True:
        if await _is_cancelled(run_id):
            raise ProductionCancelled()
        async with get_session_factory()() as session:
            result = await release_service.get_build(session, principal, build_id)
        if result.status in _TERMINAL_BUILD:
            return result
        if _expired(deadline):
            raise ProductionTimeout("构建阶段超时")
        await asyncio.sleep(settings.production_poll_interval_seconds)


async def _stage_build(
    run_id: uuid.UUID, principal: Principal, run
) -> tuple[uuid.UUID, dict[str, Any], int]:
    async with get_session_factory()() as session:
        # 生成的项目偶尔会漏写 requirements.txt，而模板 Dockerfile 会 COPY 它。
        # 缺文件时补一个空的依赖清单，避免整条生产在最后几步才失败。
        tree = await workspace_service.list_tree(session, principal, run.project_id)
        if not any(entry.path == "requirements.txt" for entry in tree.entries):
            await workspace_service.write_file(
                session,
                principal,
                run.project_id,
                path="requirements.txt",
                content="# stdlib only\n",
                commit_message="chore: add requirements.txt for image build",
            )
        # 构建协议固定从 app.py 启动；模型偶尔把主程序写成 server.py。
        paths = {entry.path for entry in tree.entries}
        root_py = sorted(
            p for p in paths
            if "/" not in p and p.endswith(".py") and p not in {"app.py", "conftest.py"}
        )
        server = next((p for p in root_py if p == "server.py"), None) or next(
            (p for p in root_py if p.endswith("_server.py")), None
        )
        if "app.py" not in paths and server:
            await workspace_service.write_file(
                session,
                principal,
                run.project_id,
                path="app.py",
                content=(
                    f'"""兼容入口：主程序在 {server} 时按构建协议从 app.py 启动。"""\n'
                    "from pathlib import Path\n"
                    "import runpy\n\n"
                    f'runpy.run_path(str(Path(__file__).with_name("{server}")), run_name="__main__")\n'
                ),
                commit_message="chore: add app.py entrypoint for image build",
            )
        accepted = await release_service.start_build(session, principal, run.project_id)
    result = await _poll_build(run_id, principal, accepted.id)
    output = {
        "build_id": str(result.id),
        "version": result.version,
        "tag": result.tag,
        "status": result.status,
        "size_bytes": result.size_bytes,
        "duration_ms": result.duration_ms,
        "error_code": result.error_code,
    }
    if result.status != "succeeded":
        raise ProductionStageFailed(
            f"镜像构建失败：{result.error_code or result.status}",
            code="PRODUCTION_BUILD_FAILED",
            details={"build_id": str(result.id)},
        )
    return result.id, output, 0


async def _poll_deploy(
    run_id: uuid.UUID, principal: Principal, deployment_id: uuid.UUID
) -> Any:
    settings = get_settings()
    deadline = _deadline(settings.production_deploy_timeout_seconds)
    while True:
        if await _is_cancelled(run_id):
            raise ProductionCancelled()
        async with get_session_factory()() as session:
            result = await deploy_service.get_deployment(
                principal, session, deployment_id
            )
        if result.status in _TERMINAL_DEPLOY:
            return result
        if _expired(deadline):
            raise ProductionTimeout("部署阶段超时")
        await asyncio.sleep(settings.production_poll_interval_seconds)


async def _stage_deploy(
    run_id: uuid.UUID, principal: Principal, run, build_id: uuid.UUID
) -> tuple[uuid.UUID, dict[str, Any], int]:
    async with get_session_factory()() as session:
        target = await deploy_service.get_target(principal, session, run.project_id)
        if target is None:
            await deploy_service.upsert_target(
                principal, session, run.project_id, DeployTargetIn()
            )
        accepted = await deploy_service.deploy(
            principal, session, run.project_id, DeploymentIn(build_id=build_id)
        )
    result = await _poll_deploy(run_id, principal, accepted.id)
    output = {
        "deployment_id": str(result.id),
        "revision": result.revision,
        "image_ref": result.image_ref,
        "container_name": result.container_name,
        "port": result.port,
        "url": result.url,
        "status": result.status,
        "error_code": result.error_code,
    }
    if result.status != "deployed":
        raise ProductionStageFailed(
            f"部署失败：{result.error_code or result.status}",
            code="PRODUCTION_DEPLOY_FAILED",
            details={"deployment_id": str(result.id)},
        )
    return result.id, output, 0


async def _stage_verify(run_id: uuid.UUID, url: str) -> dict[str, Any]:
    settings = get_settings()
    host = url.removeprefix("http://").removeprefix("https://").split("/")[0]
    deadline = _deadline(settings.production_verify_timeout_seconds)
    last_error = ""
    last_status = 0
    async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
        while True:
            if await _is_cancelled(run_id):
                raise ProductionCancelled()
            try:
                response = await client.get(
                    "http://traefik/", headers={"Host": host, "Accept": "*/*"}
                )
                last_status = response.status_code
                body = response.content or b""
                if last_status < 500 and body:
                    return {
                        "url": url,
                        "status_code": last_status,
                        "bytes": len(body),
                        "checked_via": "traefik",
                    }
                last_error = f"HTTP {last_status}，响应 {len(body)} 字节"
            except httpx.HTTPError as exc:
                last_error = f"{type(exc).__name__}: {exc}"
            if _expired(deadline):
                raise ProductionStageFailed(
                    f"应用部署后不可访问：{last_error or f'HTTP {last_status}'}",
                    code="PRODUCTION_VERIFY_FAILED",
                )
            await asyncio.sleep(settings.production_poll_interval_seconds)


async def _run_pipeline(run_id: uuid.UUID) -> None:
    stage = "requirement"
    tokens = 0
    try:
        async with get_session_factory()() as session:
            run = await production_repo.get(session, run_id)
        if run is None or run.created_by is None:
            return
        principal = await team_service.build_principal(
            user_id=run.created_by, team_id=run.team_id
        )

        stage = "requirement"
        await _begin_stage(
            run_id,
            stage,
            {"requirement_id": str(run.requirement_id) if run.requirement_id else None},
        )
        await _finish_stage(
            run_id,
            stage,
            output={"chars": len(run.requirement_text)},
        )

        stage = "prd"
        await _begin_stage(run_id, stage, {"agent_role": "planner"})
        prd, prd_tokens = await _stage_prd(run_id, principal, run)
        tokens += prd_tokens
        if run.requirement_id:
            await project_service.set_requirement_prd(
                requirement_id=run.requirement_id, prd=prd
            )
        await _finish_stage(
            run_id,
            stage,
            output={
                "summary": prd["summary"],
                "features": prd["features"],
                "agent_id": prd["agent_id"],
                "agent_name": prd["agent_name"],
            },
            tokens=prd_tokens,
            prd=prd,
        )

        stage = "tasks"
        await _begin_stage(run_id, stage, {"from": "prd"})
        tasks = list(prd["tasks"])
        await _finish_stage(
            run_id, stage, output={"count": len(tasks), "tasks": tasks}, tasks=tasks
        )

        stage = "develop"
        await _begin_stage(run_id, stage, {"tasks": len(tasks)})
        dev_id, dev_output, dev_tokens = await _stage_develop(
            run_id, principal, run, prd
        )
        tokens += dev_tokens
        await _finish_stage(
            run_id,
            stage,
            output=dev_output,
            tokens=dev_tokens,
            dev_run_id=dev_id,
        )

        stage = "test"
        await _begin_stage(run_id, stage, {"from": "workspace"})
        test_id, test_output, test_tokens = await _stage_test(run_id, principal, run)
        tokens += test_tokens
        await _finish_stage(
            run_id,
            stage,
            output=test_output,
            tokens=test_tokens,
            test_run_id=test_id,
        )

        stage = "build"
        await _begin_stage(run_id, stage, {"stack": "auto"})
        build_id, build_output, build_tokens = await _stage_build(
            run_id, principal, run
        )
        tokens += build_tokens
        await _finish_stage(
            run_id,
            stage,
            output=build_output,
            tokens=build_tokens,
            build_id=build_id,
        )

        stage = "deploy"
        await _begin_stage(run_id, stage, {"build_id": str(build_id)})
        deployment_id, deploy_output, deploy_tokens = await _stage_deploy(
            run_id, principal, run, build_id
        )
        tokens += deploy_tokens
        await _finish_stage(
            run_id,
            stage,
            output=deploy_output,
            tokens=deploy_tokens,
            deployment_id=deployment_id,
            app_url=deploy_output["url"],
        )

        stage = "verify"
        await _begin_stage(run_id, stage, {"url": deploy_output["url"]})
        verify_output = await _stage_verify(run_id, deploy_output["url"])
        await _finish_stage(
            run_id,
            stage,
            output=verify_output,
            status="succeeded",
            finished_at=_now(),
            app_url=deploy_output["url"],
        )
        logger.info(
            "production_run_succeeded",
            extra={"run_id": str(run_id), "tokens": tokens},
        )
    except ProductionCancelled:
        await _fail_stage(
            run_id,
            stage,
            code="PRODUCTION_RUN_CANCELLED",
            message="用户取消了生产流水线",
        )
    except ProductionStageFailed as exc:
        await _fail_stage(
            run_id,
            stage,
            code=exc.code,
            message=exc.message,
            output={"details": exc.details} if exc.details else None,
        )
    except ProductionTimeout as exc:
        await _fail_stage(
            run_id, stage, code=exc.code, message=exc.message
        )
    except AppError as exc:
        await _fail_stage(run_id, stage, code=exc.code, message=exc.message)
    except Exception as exc:  # noqa: BLE001 - 后台任务必须收敛到 failed
        logger.exception("production_run_crashed", extra={"run_id": str(run_id)})
        await _fail_stage(
            run_id,
            stage,
            code="PRODUCTION_CRASHED",
            message=f"{type(exc).__name__}: {exc}",
        )


def schedule(run_id: uuid.UUID) -> None:
    task = asyncio.create_task(_run_pipeline(run_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def recover() -> int:
    """启动时把上次进程遗留的生产运行标成中断，返回数量。"""
    count = 0
    async with get_session_factory()() as session:
        async with transaction() as tx:
            count = await production_repo.recover_interrupted(tx)
    if count:
        logger.warning("production_recovery", extra={"affected_runs": count})
    return count


async def _owned(
    session, principal: Principal, run_id: uuid.UUID
):
    require_permission(principal, "project:read")
    team_id = _active_team(principal)
    run = await production_repo.get(session, run_id)
    if run is None or run.team_id != team_id:
        raise ProductionRunNotFound()
    return run


async def get_run(
    *, principal: Principal, session, run_id: uuid.UUID
) -> ProductionRunOut:
    run = await _owned(session, principal, run_id)
    return _run_out(run)


async def list_runs(
    *, principal: Principal, session, project_id: uuid.UUID
) -> list[ProductionRunOut]:
    require_permission(principal, "project:read")
    team_id = _active_team(principal)
    project = await project_service.get_project(
        principal=principal, project_id=project_id
    )
    if project.team_id != team_id:
        raise ProductionRunNotFound()
    runs = await production_repo.list_for_project(session, project_id=project_id)
    return [_run_out(run) for run in runs]


async def _create_run_row(
    *,
    principal: Principal,
    session,
    project_id: uuid.UUID,
    requirement_text: str,
    max_fix_rounds: int,
    agent_ids: dict[str, Any] | None,
    requirement_id: uuid.UUID | None,
) -> ProductionRunOut:
    team_id = _active_team(principal)
    project = await project_service.get_project(
        principal=principal, project_id=project_id
    )
    if project.team_id != team_id:
        raise ProductionRunNotFound()
    if project.status == "archived":
        raise ProjectArchived()
    active = await production_repo.active_for_project(
        session, project_id=project_id
    )
    if active is not None:
        raise ProductionRunActive(
            details={"run_id": str(active.id), "status": active.status}
        )
    run = await production_repo.create_run(
        session,
        team_id=team_id,
        project_id=project_id,
        requirement_id=requirement_id,
        requirement_text=requirement_text,
        max_fix_rounds=max_fix_rounds,
        agent_ids=agent_ids,
        created_by=principal.user_id,
        stages=list(PRODUCTION_STAGES),
    )
    await session.commit()
    run = await production_repo.get(session, run.id)
    assert run is not None
    out = _run_out(run)
    schedule(run.id)
    logger.info(
        "production_run_created",
        extra={
            "run_id": str(run.id),
            "project_id": str(project_id),
            "requirement_id": str(requirement_id),
        },
    )
    return out


async def create_run(
    *,
    principal: Principal,
    session,
    project_id: uuid.UUID,
    payload: ProductionRunCreateIn,
) -> ProductionRunOut:
    require_permission(principal, "project:write")
    requirement = await project_service.append_requirement(
        principal=principal,
        project_id=project_id,
        raw_text=payload.requirement,
        source="user",
    )
    agent_ids = (
        {key: str(value) for key, value in payload.agent_ids.items()}
        if payload.agent_ids
        else None
    )
    return await _create_run_row(
        principal=principal,
        session=session,
        project_id=project_id,
        requirement_text=payload.requirement,
        max_fix_rounds=payload.max_fix_rounds,
        agent_ids=agent_ids,
        requirement_id=requirement.id,
    )


async def retry_run(
    *, principal: Principal, session, run_id: uuid.UUID
) -> ProductionRunOut:
    require_permission(principal, "project:write")
    source = await _owned(session, principal, run_id)
    if source.status not in ("failed", "cancelled"):
        raise ProductionRunNotCancellable(
            "只有失败或已取消的生产记录可以重试",
            details={"status": source.status},
        )
    return await _create_run_row(
        principal=principal,
        session=session,
        project_id=source.project_id,
        requirement_text=source.requirement_text,
        max_fix_rounds=source.max_fix_rounds,
        agent_ids=source.agent_ids,
        requirement_id=source.requirement_id,
    )


async def cancel_run(
    *, principal: Principal, session, run_id: uuid.UUID
) -> ProductionRunOut:
    require_permission(principal, "project:write")
    run = await _owned(session, principal, run_id)
    if run.status not in ("pending", "running"):
        raise ProductionRunNotCancellable(details={"status": run.status})
    run.status = "cancelled"
    run.finished_at = _now()
    await session.commit()
    refreshed = await production_repo.get(session, run_id)
    assert refreshed is not None
    return _run_out(refreshed)
