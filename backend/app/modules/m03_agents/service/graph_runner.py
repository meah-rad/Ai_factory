"""任务图执行器（Day 9）。

设计要点
--------
* **一个图一个 asyncio 任务**，共享 `Semaphore` 限制同时执行的图数量；
  步骤之间不共享状态，所有状态都在数据库里 —— 这样暂停、取消、恢复都只需
  改库，执行循环下一轮自然读到。
* **暂停不退出任务**：循环每轮重读 `graph.status`，`paused` 就 sleep 1 继续。
  如果退出任务，恢复时就没有「正在跑」的协程了，得另建一套恢复逻辑。
* **取消只在步骤边界生效**：正在调用模型的节点不会被打断（中止 HTTP 会留下
  半截的用量与不确定性），但取消后不会再启动新节点。
* **超时按节点**：`asyncio.wait_for` 包住单次 Agent 调用；超时不算上游错误，
  归因为 `STEP_TIMEOUT`，便于用户区分「模型太慢」与「模型报错」。
* **重启只标中断**：进程重启时 `recover_interrupted()` 把 running/paused 的图
  标为 failed，而不是假装还在跑 —— 静默卡在 running 是最糟的体验。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session_factory, transaction
from app.core.errors import AppError
from app.modules.m03_agents.models.graph import TaskGraph, TaskNode
from app.modules.m03_agents.repo import graph_repo
from app.modules.m03_agents.service import agent_service

logger = logging.getLogger(__name__)

#: 同时执行的图数量上限（每个图内部还有 max_parallelism 个节点在并发）。
_MAX_CONCURRENT_GRAPHS = 2
#: 节点失败后的退避（秒），长度决定最多自动重试几轮。
_RETRY_BACKOFF_SECONDS = (2.0, 5.0, 10.0)
#: 等待「有没有节点就绪」的轮询间隔。
_IDLE_POLL_SECONDS = 0.5
#: 暂停时的轮询间隔。
_PAUSED_POLL_SECONDS = 1.0

_semaphore = asyncio.Semaphore(_MAX_CONCURRENT_GRAPHS)
_tasks: set[asyncio.Task[None]] = set()


def schedule(graph_id: uuid.UUID) -> None:
    """把图丢给后台执行。同一进程内的重复调度会被忽略。"""

    for task in _tasks:
        if task.get_name() == f"graph:{graph_id}":
            return
    task = asyncio.create_task(_run_guarded(graph_id), name=f"graph:{graph_id}")
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _run_guarded(graph_id: uuid.UUID) -> None:
    try:
        async with _semaphore:
            await run_graph(graph_id)
    except asyncio.CancelledError:  # pragma: no cover - 进程退出
        raise
    except Exception:  # noqa: BLE001 - 后台任务不能让异常消失
        logger.exception("graph_crashed", extra={"graph_id": str(graph_id)})
        await _mark_failed(graph_id, code="GRAPH_CRASHED", message="执行器内部错误，已中止")


async def run_graph(graph_id: uuid.UUID) -> None:
    factory = get_session_factory()

    async with factory() as session:
        graph = await graph_repo.get_any(session, graph_id)
        if graph is None:
            return
        if graph.status in ("succeeded", "failed", "cancelled"):
            return
        async with transaction() as tx:
            await graph_repo.set_status(
                tx, graph_id=graph_id, status="running", started=True
            )
            await graph_repo.add_event(
                tx, graph_id=graph_id, kind="graph_status", to_status="running"
            )

    while True:
        await asyncio.sleep(0)
        async with factory() as session:
            graph = await graph_repo.get_any(session, graph_id)
            if graph is None:
                return
            if graph.status == "cancelled":
                logger.info("graph_cancelled", extra={"graph_id": str(graph_id)})
                return
            if graph.status == "paused":
                await asyncio.sleep(_PAUSED_POLL_SECONDS)
                continue

            nodes = _ordered_nodes(graph)
            status_of = {node.node_key: node.status for node in nodes}
            predecessors = _predecessors(graph, {node.id: node.node_key for node in nodes})

            ready = [
                node
                for node in nodes
                if node.status == "pending"
                and all(status_of.get(key) == "succeeded" for key in predecessors.get(node.node_key, ()))
            ]

            if ready:
                batch = ready[: max(1, graph.max_parallelism)]
                await asyncio.gather(
                    *(
                        _execute_node(
                            session=session,
                            graph=graph,
                            node=node,
                            upstream=_upstream_output(nodes, predecessors, node.node_key),
                        )
                        for node in batch
                    )
                )
                continue

            if any(node.status == "running" for node in nodes):
                await asyncio.sleep(_IDLE_POLL_SECONDS)
                continue

            blocked = [
                node
                for node in nodes
                if node.status == "pending"
                and any(status_of.get(key) == "failed" for key in predecessors.get(node.node_key, ()))
            ]
            if blocked:
                await _finish(
                    session,
                    graph_id,
                    status="failed",
                    code="GRAPH_BLOCKED",
                    message=f"上游节点失败，无法继续：{blocked[0].name}",
                )
                return

            # 没有就绪、没有运行、没有阻塞 → 全部结束
            failed = [node for node in nodes if node.status == "failed"]
            if failed:
                first = failed[0]
                await _finish(
                    session,
                    graph_id,
                    status="failed",
                    code="GRAPH_NODE_FAILED",
                    message=f"节点 {first.name} 失败：{first.error_message or first.error_code or '未知错误'}",
                )
                return

            last_output = _last_output(nodes)
            await _finish(
                session,
                graph_id,
                status="succeeded",
                output={"text": last_output} if last_output else None,
            )
            return


async def _execute_node(
    *,
    session: AsyncSession,
    graph: TaskGraph,
    node: TaskNode,
    upstream: str,
) -> None:
    """执行单个节点，失败按 `graph.max_attempts` 重试。"""

    input_text = upstream or graph.input_text
    image_input = input_text

    for attempt in range(1, graph.max_attempts + 1):
        async with transaction() as tx:
            await graph_repo.update_node(
                tx,
                node_id=node.id,
                status="running",
                attempts=attempt,
                input_text=image_input,
                error_code=None,
                error_message=None,
                started_at=True,
            )
            await graph_repo.add_event(
                tx,
                graph_id=graph.id,
                node_id=node.id,
                kind="node_status",
                from_status="pending",
                to_status="running",
                detail={"attempt": attempt},
            )

        try:
            result = await asyncio.wait_for(
                agent_service.execute_agent(
                    team_id=graph.team_id,
                    agent_id=node.agent_id,
                    user_input=image_input,
                    project_id=graph.project_id,
                ),
                timeout=graph.step_timeout_seconds,
            )
        except asyncio.TimeoutError:
            error = AppError(
                f"节点执行超过 {graph.step_timeout_seconds} 秒已被中止",
                code="STEP_TIMEOUT",
                status_code=504,
                details={"timeout_seconds": graph.step_timeout_seconds},
            )
            failure = error
        except AppError as exc:
            failure = exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("graph_node_crashed", extra={"node_id": str(node.id)})
            failure = AppError(
                "节点执行异常",
                code="STEP_CRASHED",
                status_code=500,
                details={"error": str(exc)},
            )
        else:
            async with transaction() as tx:
                await graph_repo.update_node(
                    tx,
                    node_id=node.id,
                    status="succeeded",
                    output=result.model_dump(mode="json"),
                    prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                    total_tokens=result.total_tokens,
                    latency_ms=result.latency_ms,
                    mark_finished=True,
                )
                await graph_repo.add_event(
                    tx,
                    graph_id=graph.id,
                    node_id=node.id,
                    kind="node_status",
                    from_status="running",
                    to_status="succeeded",
                    detail={"tokens": result.total_tokens, "attempt": attempt},
                )
            return

        if attempt < graph.max_attempts:
            backoff = _RETRY_BACKOFF_SECONDS[min(attempt - 1, len(_RETRY_BACKOFF_SECONDS) - 1)]
            logger.warning(
                "graph_node_retry",
                extra={"node_id": str(node.id), "attempt": attempt, "code": failure.code},
            )
            async with transaction() as tx:
                await graph_repo.update_node(
                    tx,
                    node_id=node.id,
                    status="pending",
                    error_code=failure.code,
                    error_message=failure.message[:512],
                    finished_at=None,
                )
            await asyncio.sleep(backoff)
            continue

        await _mark_node_failed(session, graph, node, failure, attempts=attempt)
        return


async def _mark_node_failed(
    session: AsyncSession, graph: TaskGraph, node: TaskNode, error: AppError, *, attempts: int
) -> None:
    async with transaction() as tx:
        await graph_repo.update_node(
            tx,
            node_id=node.id,
            status="failed",
            error_code=error.code,
            error_message=error.message[:512],
            attempts=attempts,
            mark_finished=True,
        )
        await graph_repo.add_event(
            tx,
            graph_id=graph.id,
            node_id=node.id,
            kind="node_status",
            to_status="failed",
            detail={"code": error.code},
        )


async def _finish(
    session: AsyncSession,
    graph_id: uuid.UUID,
    *,
    status: str,
    code: str | None = None,
    message: str | None = None,
    output: dict[str, Any] | None = None,
) -> None:
    async with transaction() as tx:
        await graph_repo.set_status(
            tx,
            graph_id=graph_id,
            status=status,
            error_code=code,
            error_message=message,
            output=output,
            finished=True,
        )
        await graph_repo.add_event(
            tx,
            graph_id=graph_id,
            kind="graph_status",
            to_status=status,
            detail={"code": code} if code else None,
        )


async def _mark_failed(graph_id: uuid.UUID, *, code: str, message: str) -> None:
    factory = get_session_factory()
    async with factory() as session:
        async with transaction() as tx:
            await graph_repo.set_status(
                tx,
                graph_id=graph_id,
                status="failed",
                error_code=code,
                error_message=message,
                finished=True,
            )


def _ordered_nodes(graph: TaskGraph) -> list[TaskNode]:
    return sorted(graph.nodes, key=lambda item: item.node_key)


def _predecessors(
    graph: TaskGraph, key_by_id: dict[uuid.UUID, str]
) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for edge in graph.edges:
        from_key = key_by_id.get(edge.from_node_id)
        to_key = key_by_id.get(edge.to_node_id)
        if from_key and to_key:
            result.setdefault(to_key, []).append(from_key)
    return result


def _upstream_output(
    nodes: list[TaskNode], predecessors: dict[str, list[str]], node_key: str
) -> str:
    by_key = {node.node_key: node for node in nodes}
    parts: list[str] = []
    for key in predecessors.get(node_key, []):
        node = by_key.get(key)
        if node is None or not node.output:
            continue
        parts.append(_text_of(node.output))
    return "\n\n".join(part for part in parts if part)


def _last_output(nodes: list[TaskNode]) -> str:
    for node in sorted(
        (item for item in nodes if item.output and item.finished_at),
        key=lambda item: item.finished_at,  # type: ignore[arg-type,return-value]
        reverse=True,
    ):
        return _text_of(node.output)
    return ""


def _text_of(output: Any) -> str:
    if not isinstance(output, dict):
        return str(output)
    data = output.get("data")
    if data is not None:
        import json

        return json.dumps(data, ensure_ascii=False, indent=2)
    return str(output.get("text") or "")


async def recover() -> None:
    """启动时把中断的图标记出来，而不是让它们永远停在 running。"""

    factory = get_session_factory()
    async with factory() as session:
        async with transaction() as tx:
            count = await graph_repo.recover_interrupted(tx)
    if count:
        logger.warning("graph_recovery", extra={"affected_graphs": count})
