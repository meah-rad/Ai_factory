"""M03 开发流水线执行器（Day 12，ADR-028）。

一条 run 在后台协程里串行走完：

    plan → design → code → test ──失败──▶ fix → test ──…──▶ tester → summary
                            └──通过──▶ tester

* **同一项目只允许一个运行**（创建时已拦），执行侧再用信号量串行，避免两个
  协程同时往一个工作区写文件。
* **测试是平台的确定性动作**：走 `run_command` 工具在沙箱里跑
  `python -m unittest discover -v`，退出码写进 `DevRun.test_exit_code`。
  模型只负责写测试、读失败、改代码，不能自证「测试通过」。
* **取消在阶段边界生效**：每一步开始前重读状态，`cancelled` 就停；正在跑的
  模型调用不打断（中止 HTTP 会留下半截用量）。
* **每一步都留痕**：`m03_dev_steps` 记录该阶段用的 Agent 版本、输入、输出、
  token、耗时与错误，便于回放与定位是哪个角色拖垮了链路。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.core.db import get_session_factory, transaction
from app.core.errors import AppError
from app.core.tool_runtime import ToolContext, execute_tool
from app.modules.m03_agents.repo import dev_repo
from app.modules.m03_agents.service import agent_service
from app.modules.m03_agents.service.workspace_port import get_workspace_port
from app.modules.m05_skills.service import skill_service

logger = logging.getLogger(__name__)

#: 同时执行的开发流水线数量。写文件是互斥资源，串行最稳。
_MAX_CONCURRENT_DEV_RUNS = 1
#: 单次测试命令的超时（秒）。沙箱侧也有上限，这里给模型的项目留足时间。
_TEST_TIMEOUT_SECONDS = 180
#: 喂给下一阶段的上游产出截断，防止提示词无限膨胀。
_PROMPT_ARTIFACT_CHARS = 6000

_semaphore = asyncio.Semaphore(_MAX_CONCURRENT_DEV_RUNS)


class _Aborted(Exception):
    """阶段边界发现运行已被取消：安静退出，不把取消记成失败。"""
_tasks: set[asyncio.Task[None]] = set()


def schedule(run_id: uuid.UUID) -> None:
    """把流水线丢给后台执行；同一进程内重复调度会被忽略。"""

    name = f"dev-run:{run_id}"
    for task in _tasks:
        if task.get_name() == name:
            return
    task = asyncio.create_task(_run_guarded(run_id), name=name)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def recover() -> int:
    """启动时把上次进程遗留的开发运行标成中断，返回数量。"""
    factory = get_session_factory()
    async with factory() as session:
        async with transaction() as tx:
            count = await dev_repo.recover_interrupted(tx)
    if count:
        logger.warning("dev_run_recovery", extra={"affected_runs": count})
    return count


async def _run_guarded(run_id: uuid.UUID) -> None:
    try:
        async with _semaphore:
            await run_dev(run_id)
    except asyncio.CancelledError:  # pragma: no cover - 进程退出
        raise
    except Exception:  # noqa: BLE001 - 后台任务不能让异常消失
        logger.exception("dev_run_crashed", extra={"run_id": str(run_id)})
        await _mark_failed(run_id, code="DEV_RUN_CRASHED", message="执行器内部错误，已中止")


def _now() -> datetime:
    return datetime.now(timezone.utc)


_TEXT_SUFFIXES = {
    ".py", ".md", ".txt", ".json", ".toml", ".yml", ".yaml", ".ini", ".cfg",
    ".html", ".css", ".js", ".jsx", ".ts", ".tsx", ".sql", ".sh", ".dockerfile",
}
_CONTEXT_MAX_FILES = 20
_CONTEXT_MAX_CHARS = 12_000
_CONTEXT_MAX_FILE_BYTES = 100_000


async def _mark_failed(run_id: uuid.UUID, *, code: str, message: str) -> None:
    factory = get_session_factory()
    async with factory() as session:
        async with transaction() as tx:
            await dev_repo.set_status(
                tx,
                run_id=run_id,
                status="failed",
                error_code=code,
                error_message=message[:2000],
                finished_at=_now(),
            )


async def run_dev(run_id: uuid.UUID) -> None:
    factory = get_session_factory()

    async with factory() as session:
        run = await dev_repo.get_any(session, run_id)
        if run is None or run.status not in ("pending", "running"):
            return
        snapshot = dict(run.agent_snapshot)
        requirement = run.requirement
        project_id = run.project_id
        team_id = run.team_id
        max_fix_rounds = run.max_fix_rounds
        incremental = bool(getattr(run, "incremental", False))
        async with transaction() as tx:
            await dev_repo.set_status(
                tx, run_id=run_id, status="running", stage="plan", started_at=_now()
            )

    async with factory() as session:
        project_skills = await skill_service.resolve_project_skills(
            session, team_id=team_id, project_id=project_id
        )
    skill_prompt = skill_service.render_prompt(project_skills)
    workspace_context = ""
    if incremental:
        factory = get_session_factory()
        async with factory() as session:
            workspace_context = await get_workspace_port().incremental_context(
                session, project_id=project_id, team_id=team_id
            )

    def contextualize(prompt: str) -> str:
        prefix = ""
        if skill_prompt:
            prefix += skill_prompt + "\n\n"
        if workspace_context:
            prefix += workspace_context + "\n\n"
        return prefix + prompt

    tokens = 0
    try:
        plan = await _stage(
            run_id,
            stage="plan",
            round_no=0,
            agent=snapshot["planner"],
            prompt=contextualize(_planner_prompt(requirement)),
            team_id=team_id,
            project_id=project_id,
        )
        tokens += plan["tokens"]

        design = await _stage(
            run_id,
            stage="design",
            round_no=0,
            agent=snapshot["architect"],
            prompt=contextualize(_architect_prompt(requirement, plan["text"])),
            team_id=team_id,
            project_id=project_id,
        )
        tokens += design["tokens"]

        code = await _stage(
            run_id,
            stage="code",
            round_no=0,
            agent=snapshot["coder"],
            prompt=contextualize(_coder_prompt(requirement, plan["text"], design["text"])),
            team_id=team_id,
            project_id=project_id,
        )
        tokens += code["tokens"]

        test = await _test(
            run_id, round_no=0, team_id=team_id, project_id=project_id
        )
        round_no = 0
        while test["exit_code"] != 0 and round_no < max_fix_rounds:
            round_no += 1
            fix = await _stage(
                run_id,
                stage="fix",
                round_no=round_no,
                agent=snapshot["coder"],
                prompt=contextualize(_fix_prompt(requirement, design["text"], test["output"])),
                team_id=team_id,
                project_id=project_id,
            )
            tokens += fix["tokens"]
            test = await _test(
                run_id, round_no=round_no, team_id=team_id, project_id=project_id
            )

        tester = await _stage(
            run_id,
            stage="tester",
            round_no=round_no,
            agent=snapshot["tester"],
            prompt=contextualize(
                _tester_prompt(
                    requirement, test["exit_code"], test["output"], round_no
                )
            ),
            team_id=team_id,
            project_id=project_id,
        )
        tokens += tester["tokens"]

        reviewer_passed = _tester_verdict(tester["text"])
        passed = test["exit_code"] == 0 and reviewer_passed is True
        if test["exit_code"] != 0:
            error_code = "DEV_TESTS_FAILED"
            error_message = f"测试在 {max_fix_rounds} 轮修复后仍未通过（exit={test['exit_code']}）"
        elif reviewer_passed is False:
            error_code = "DEV_REVIEW_FAILED"
            error_message = "Tester 发现未解决的缺陷，开发流水线未通过"
        elif reviewer_passed is None:
            error_code = "DEV_TESTER_VERDICT_MISSING"
            error_message = "Tester 未按要求给出明确的通过/未通过结论，开发流水线未通过"
        else:
            error_code = None
            error_message = None

        async with transaction() as tx:
            await dev_repo.set_status(
                tx,
                run_id=run_id,
                status="succeeded" if passed else "failed",
                stage="summary",
                round=round_no,
                total_tokens=tokens,
                test_exit_code=test["exit_code"],
                output={
                    "summary": tester["text"],
                    "plan": plan["text"],
                    "design": design["text"],
                    "code_notes": code["text"],
                    "test_output": test["output"],
                    "tester": tester["text"],
                    "rounds": round_no,
                },
                error_code=error_code,
                error_message=error_message,
                finished_at=_now(),
            )
    except _Aborted:
        logger.info("dev_run_cancelled", extra={"run_id": str(run_id)})
        return
    except AppError as exc:
        await _mark_failed(
            run_id, code=exc.code, message=f"{exc.message} {exc.details or ''}".strip()
        )
    except Exception:  # noqa: BLE001
        logger.exception("dev_run_error", extra={"run_id": str(run_id)})
        await _mark_failed(
            run_id, code="DEV_RUN_CRASHED", message="执行开发流水线时出现内部错误"
        )


async def _is_cancelled(run_id: uuid.UUID) -> bool:
    factory = get_session_factory()
    async with factory() as session:
        run = await dev_repo.get_any(session, run_id)
        return run is None or run.status == "cancelled"


async def _stage(
    run_id: uuid.UUID,
    *,
    stage: str,
    round_no: int,
    agent: dict,
    prompt: str,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
) -> dict:
    if await _is_cancelled(run_id):
        raise _Aborted()

    started_at = _now()
    factory = get_session_factory()
    async with factory() as session:
        async with transaction() as tx:
            step = await dev_repo.add_step(
                tx,
                run_id=run_id,
                stage=stage,
                round=round_no,
                agent_id=uuid.UUID(str(agent["id"])),
                agent_name=agent["name"],
                agent_version=agent["version"],
                status="running",
                input_text=prompt[:_PROMPT_ARTIFACT_CHARS],
                started_at=started_at,
            )
            step_id = step.id
            await dev_repo.set_status(
                tx, run_id=run_id, stage=stage, round=round_no
            )

    try:
        result = await agent_service.execute_agent(
            team_id=team_id,
            agent_id=uuid.UUID(str(agent["id"])),
            user_input=prompt,
            project_id=project_id,
        )
    except AppError as exc:
        async with transaction() as tx:
            await dev_repo.update_step(
                tx,
                step_id=step_id,
                status="failed",
                error_code=exc.code,
                error_message=str(exc.message)[:2000],
                finished_at=_now(),
            )
        raise

    text = result.text or ""
    async with transaction() as tx:
        await dev_repo.update_step(
            tx,
            step_id=step_id,
            status="succeeded",
            output={
                "text": text,
                "data": result.data,
                "tool_calls": [call.model_dump(mode="json") for call in result.tool_calls],
            },
            tokens=result.total_tokens,
            latency_ms=result.latency_ms,
            finished_at=_now(),
        )
        # 阶段结束就累计到 run 上：前端轮询能实时看到花费，而不是等最终摘要。
        await _bump_tokens(tx, run_id=run_id, tokens=result.total_tokens)
    return {"text": text, "tokens": result.total_tokens, "tool_calls": result.tool_calls}


async def _bump_tokens(session, *, run_id: uuid.UUID, tokens: int) -> None:
    if tokens <= 0:
        return
    run = await dev_repo.get_any(session, run_id)
    if run is None:
        return
    await dev_repo.set_status(session, run_id=run_id, total_tokens=run.total_tokens + tokens)


async def _test(
    run_id: uuid.UUID,
    *,
    round_no: int,
    team_id: uuid.UUID,
    project_id: uuid.UUID,
) -> dict:
    if await _is_cancelled(run_id):
        raise _Aborted()

    factory = get_session_factory()
    async with factory() as session:
        async with transaction() as tx:
            step = await dev_repo.add_step(
                tx,
                run_id=run_id,
                stage="test",
                round=round_no,
                agent_id=None,
                agent_name=None,
                agent_version=None,
                status="running",
                input_text="python -m unittest discover -v",
                started_at=_now(),
            )
            step_id = step.id

    outcome = await execute_tool(
        "run_command",
        ToolContext(team_id=team_id, project_id=project_id),
        {
            "argv": ["python", "-m", "unittest", "discover", "-v"],
            "timeout_seconds": _TEST_TIMEOUT_SECONDS,
        },
    )
    exit_code = outcome.exit_code if outcome.exit_code is not None else -1
    output = outcome.content or outcome.error_code or ""
    async with transaction() as tx:
        await dev_repo.update_step(
            tx,
            step_id=step_id,
            status="succeeded" if exit_code == 0 else "failed",
            output={"exit_code": exit_code, "output": output[:8000]},
            error_code=None if exit_code == 0 else (outcome.error_code or "DEV_TESTS_FAILED"),
            error_message=None if exit_code == 0 else output[:2000],
            finished_at=_now(),
        )
        await dev_repo.set_status(tx, run_id=run_id, test_exit_code=exit_code)
    return {"exit_code": exit_code, "output": output}


def _planner_prompt(requirement: str) -> str:
    return (
        "你是需求分析师（Planner）。把下面的需求拆成可执行的开发计划。\n\n"
        f"## 需求\n{requirement}\n\n"
        "## 输出要求\n"
        "1. 功能清单（编号，每条一句话，覆盖增删改查与校验）；\n"
        "2. 数据模型（字段名、类型、约束）；\n"
        "3. 约束与假设（只写真正的取舍，不要客套）；\n"
        "4. 验收标准（可被测试验证的行为）。\n"
        "总字数控制在 400 字以内，给结论，不要复述推理过程。\n"
        "用 Markdown，不要写代码。"
    )


def _architect_prompt(requirement: str, plan: str) -> str:
    return (
        "你是架构师（Architect）。基于需求与计划，给出**可直接编码**的技术方案。\n\n"
        f"## 需求\n{requirement}\n\n## 计划\n{plan[:_PROMPT_ARTIFACT_CHARS]}\n\n"
        "## 输出要求\n"
        "1. 文件清单：每个文件的路径与职责（必须包含一个 `tests/` 下的测试文件）；\n"
        "2. 关键数据结构与函数签名；\n"
        "3. 测试策略：用 Python 标准库 unittest，测试文件放在 `tests/test_*.py`，"
        "运行命令必须是 `python -m unittest discover -v`；\n"
        "4. 运行方式（例如 `python -m <module>`），不引入第三方依赖。\n"
        "总字数控制在 500 字以内，只给方案结论，不要复述推理过程。\n"
        "用 Markdown，不要输出完整实现。"
    )


def _coder_prompt(requirement: str, plan: str, design: str) -> str:
    return (
        "你是工程师（Coder）。用工具把方案落成真实文件，然后在工作区里自测。\n\n"
        f"## 需求\n{requirement}\n\n## 计划\n{plan[:_PROMPT_ARTIFACT_CHARS]}\n\n"
        f"## 技术方案\n{design[:_PROMPT_ARTIFACT_CHARS]}\n\n"
        "## 硬性要求\n"
        "1. 只能使用 read_file / write_file / list_dir / run_command 这些工具操作工作区，"
        "路径相对项目根目录；\n"
        "2. 按方案创建所有源文件与 `tests/test_*.py`；测试只用标准库 unittest；\n"
        "3. 写完先运行 `python -m unittest discover -v`，失败就继续改，直到通过；\n"
        "4. 不要只描述代码，必须真的写入文件；完成后用 3 句话总结改了哪些文件。"
    )


def _fix_prompt(requirement: str, design: str, test_output: str) -> str:
    return (
        "你是工程师（Coder）。上一轮实现没有通过测试，请根据失败输出修复。\n\n"
        f"## 需求\n{requirement}\n\n## 技术方案\n{design[:_PROMPT_ARTIFACT_CHARS]}\n\n"
        f"## 测试失败输出\n{test_output[:6000]}\n\n"
        "## 要求\n"
        "1. 先读失败用例涉及的源文件，定位原因，不要盲目重写全部文件；\n"
        "2. 用 write_file 修改后，重新运行 `python -m unittest discover -v` 验证；\n"
        "3. 若测试本身写错了，可以修测试，但要在总结里说明理由。"
    )


def _tester_verdict(text: str) -> bool | None:
    """Parse the review gate's required first-line verdict; unknown output fails closed."""
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    while first.startswith("#"):
        first = first[1:].strip()
    normalized = first.casefold().replace(" ", "")
    if normalized.startswith(("结论：未通过", "结论:未通过", "结论：不通过", "结论:不通过", "结论：失败", "结论:失败", "verdict:fail")):
        return False
    if normalized.startswith(("结论：通过", "结论:通过", "verdict:pass")):
        return True
    return None


def _tester_prompt(
    requirement: str, exit_code: int, test_output: str, rounds: int
) -> str:
    return (
        "你是测试工程师（Tester）。开发流水线已结束，请复核结果并给出结论。\n\n"
        f"## 需求\n{requirement}\n\n"
        f"## 平台测试结果\nexit_code={exit_code}，修复轮次={rounds}\n\n"
        f"## 测试输出\n{test_output[:6000]}\n\n"
        "## 输出要求\n"
        "第一行必须严格写成且只能选择其一：结论：通过 或 结论：未通过。存在任何未解决的验收缺陷时必须判为未通过，即使自动化测试退出码为 0。\n"
        "随后说明依据；未通过时列缺陷与最小修复建议；通过时列出已验证行为和未覆盖项。\n"
        "用 Markdown，不要重复粘贴整段测试输出。"
    )
