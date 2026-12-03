"""M03 流水线执行器（Day 8，V1.0 线性链）。

为什么不放在请求里同步跑
------------------------
Day 7 实测：一次 Planner 执行 52 秒，四个 Agent 串起来就是 3–4 分钟。
同步 HTTP 请求会被前端代理/浏览器/网关任何一环掐断（Day 7 已经踩过一次
`socket hang up`）。所以这里改成：接口立即返回 `202 + pipeline_id`，
后台任务执行，前端轮询。

为什么用进程内 asyncio 任务而不是 Celery
----------------------------------------
Celery 需要 worker 进程 + broker 消息体 + 结果后端，V1.0 只有单实例部署，
收益是「重启后任务还在」。但**重启恢复在这里本来就是不可靠的**：模型调用
不能断点续跑，最诚实的做法是「重启后明确标记为中断，让用户重跑」。
因此先保留 `asyncio.create_task` + 信号量限流，把 Celery 推迟到多实例/多用户
并发真正成为瓶颈时（Day 27 会重新评估）。

取消语义
--------
取消是**步骤边界生效**的：已经在飞的模型调用不会被打断（没有可靠的取消方式，
强行断开会浪费已花的 token 且留下半截状态）。取消后当前步骤跑完即停止。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from app.core.db import get_session_factory, transaction
from app.core.errors import AppError
from app.modules.m03_agents.repo import pipeline_repo
from app.modules.m03_agents.service import agent_service

logger = logging.getLogger(__name__)

#: 同时最多跑两条流水线。每条流水线自己是一串模型调用，
#: 并发太高会把上游打满、也会让「谁在花钱」变得难以解释。
_MAX_CONCURRENT_PIPELINES = 2
_RETRY_BACKOFF_SECONDS = (2.0, 5.0, 10.0)

_semaphore = asyncio.Semaphore(_MAX_CONCURRENT_PIPELINES)
_tasks: set[asyncio.Task[None]] = set()


def schedule(pipeline_id: uuid.UUID) -> None:
    """把流水线交给后台执行；调用方（API）已经校验过权限与状态。"""

    task = asyncio.create_task(_run_guarded(pipeline_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _run_guarded(pipeline_id: uuid.UUID) -> None:
    async with _semaphore:
        try:
            await run_pipeline(pipeline_id)
        except Exception:  # noqa: BLE001 - 后台任务必须兜底，否则静默丢失
            logger.exception("pipeline crashed", extra={"pipeline_id": str(pipeline_id)})
            await _mark_failed(
                pipeline_id,
                code="PIPELINE_CRASHED",
                message="执行器内部错误，请查看后端日志",
            )


async def _load(pipeline_id: uuid.UUID) -> tuple[Any, list[Any]] | None:
    async with get_session_factory()() as session:
        pipeline = await pipeline_repo.get(
            session, pipeline_id=pipeline_id, team_id=await _team_of(session, pipeline_id)
        )
        if pipeline is None:
            return None
        return pipeline, list(pipeline.steps)


async def _team_of(session: Any, pipeline_id: uuid.UUID) -> uuid.UUID:
    from sqlalchemy import select

    from app.modules.m03_agents.models.pipeline import Pipeline

    result = await session.execute(select(Pipeline.team_id).where(Pipeline.id == pipeline_id))
    return result.scalar_one()


async def _status(pipeline_id: uuid.UUID) -> str:
    async with get_session_factory()() as session:
        from sqlalchemy import select

        from app.modules.m03_agents.models.pipeline import Pipeline

        result = await session.execute(select(Pipeline.status).where(Pipeline.id == pipeline_id))
        return str(result.scalar_one_or_none() or "")


async def _mark_failed(pipeline_id: uuid.UUID, *, code: str, message: str) -> None:
    async with transaction() as session:
        await pipeline_repo.set_status(
            session,
            pipeline_id=pipeline_id,
            status="failed",
            error_code=code,
            error_message=message,
            finished=True,
        )


def _text_of(out: Any) -> str:
    if out.data is not None:
        import json

        return json.dumps(out.data, ensure_ascii=False, indent=2)
    return out.text


async def run_pipeline(pipeline_id: uuid.UUID) -> None:
    loaded = await _load(pipeline_id)
    if loaded is None:
        return
    pipeline, steps = loaded

    async with transaction() as session:
        await pipeline_repo.set_status(
            session, pipeline_id=pipeline_id, status="running", started=True
        )

    previous_output = pipeline.input_text
    last_step_output: Any = None

    for step in steps:
        if await _status(pipeline_id) == "cancelled":
            return

        async with transaction() as session:
            await pipeline_repo.update_step(
                session,
                step_id=step.id,
                status="running",
                attempts=step.attempts + 1,
                input_text=previous_output,
                started_at=True,
                error_code=None,
                error_message=None,
            )

        result = None
        last_error: AppError | None = None
        for attempt in range(1, pipeline.max_attempts + 1):
            try:
                result = await agent_service.execute_agent(
                    team_id=pipeline.team_id,
                    agent_id=step.agent_id,
                    user_input=previous_output,
                    project_id=pipeline.project_id,
                )
                break
            except AppError as exc:
                last_error = exc
                logger.warning(
                    "pipeline step failed",
                    extra={
                        "pipeline_id": str(pipeline_id),
                        "step": step.seq,
                        "attempt": attempt,
                        "code": exc.code,
                    },
                )
                if attempt < pipeline.max_attempts:
                    delay = _RETRY_BACKOFF_SECONDS[min(attempt - 1, len(_RETRY_BACKOFF_SECONDS) - 1)]
                    await asyncio.sleep(delay)
                    if await _status(pipeline_id) == "cancelled":
                        return
                    async with transaction() as session:
                        await pipeline_repo.update_step(
                            session, step_id=step.id, attempts=attempt + 1
                        )

        if result is None:
            code = last_error.code if last_error else "PIPELINE_STEP_FAILED"
            message = str(last_error.message) if last_error else "步骤失败"
            async with transaction() as session:
                await pipeline_repo.update_step(
                    session,
                    step_id=step.id,
                    status="failed",
                    error_code=code,
                    error_message=message,
                    mark_finished=True,
                )
                await pipeline_repo.set_status(
                    session,
                    pipeline_id=pipeline_id,
                    status="failed",
                    error_code=code,
                    error_message=f"第 {step.seq} 步（{step.agent_name}）失败：{message}",
                    finished=True,
                )
            return

        step_output = {"text": result.text, "data": result.data}
        async with transaction() as session:
            await pipeline_repo.update_step(
                session,
                step_id=step.id,
                status="succeeded",
                output=step_output,
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                total_tokens=result.total_tokens,
                latency_ms=result.latency_ms,
                error_code=None,
                error_message=None,
                mark_finished=True,
            )

        last_step_output = step_output
        previous_output = _text_of(result)

    if await _status(pipeline_id) == "cancelled":
        return

    async with transaction() as session:
        await pipeline_repo.set_status(
            session,
            pipeline_id=pipeline_id,
            status="succeeded",
            output=last_step_output,
            finished=True,
        )


async def recover() -> int:
    """启动时把上一次进程遗留的 running/pending 流水线标成中断。"""

    async with transaction() as session:
        count = await pipeline_repo.recover_interrupted(session)
    if count:
        logger.warning("marked %s interrupted pipeline rows as failed", count)
    return count
