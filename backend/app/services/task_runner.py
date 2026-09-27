"""后台 engine 协程的统一调度入口。

直接 `asyncio.create_task(engine.start())` 会让异常默默丢进 event loop —
玩家端只会看到对局卡死、没有任何错误反馈。本模块把 done callback 标准化：
- 异常类型写入 logger（不写可能包含敏感正文的 traceback）
- engine.add_log 一条 task_failure 私密日志
- 通过 engine.emit 广播 task_error，前端可挂横幅
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Coroutine

from app.domain.log_audience import LogAudienceType

logger = logging.getLogger(__name__)


def submit(name: str, coro: Coroutine) -> asyncio.Task:
    """Submit a named background coroutine and log uncaught exceptions."""
    task = asyncio.create_task(coro, name=name)
    task.add_done_callback(lambda t: _on_generic_done(t, name))
    return task


def _on_generic_done(task: asyncio.Task, name: str) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is None:
        return
    logger.error(
        "Background task %s failed: %s",
        name,
        type(exc).__name__,
    )


def spawn_engine_task(coro: Coroutine, engine: Any, *, label: str) -> asyncio.Task:
    task = asyncio.create_task(coro)
    task.add_done_callback(lambda t: _on_done(t, engine, label))
    return task


def _on_done(task: asyncio.Task, engine: Any, label: str) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc is None:
        return
    logger.error(
        "Engine task %s failed: %s",
        label,
        type(exc).__name__,
    )
    engine.task_failed = True
    engine.current_action_role = None
    engine.current_action_message = None
    engine.waiting_for_human = None
    engine.human_action_type = None
    engine.human_action_options = {}
    engine.human_action_phase_id = None
    try:
        engine.add_log(
            "task_failure",
            f"后台任务 {label} 异常：{type(exc).__name__}",
            audience=LogAudienceType.GOD,
            meta={
                "label": label,
                "error_type": type(exc).__name__,
                "error": type(exc).__name__,
            },
        )
    except Exception as log_error:
        logger.error("Failed to write task_failure log for %s: %s", label, type(log_error).__name__)

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    loop.create_task(_emit_error(engine, label, exc))


async def _emit_error(engine: Any, label: str, exc: BaseException) -> None:
    try:
        await engine.emit(
            "task_error",
            {
                "label": label,
                "error_type": type(exc).__name__,
                "message": "对局流程异常中断，请终止本局或联系管理员",
            },
        )
    except Exception as broadcast_error:
        logger.error("Failed to broadcast task_error for %s: %s", label, type(broadcast_error).__name__)
    try:
        emit_state = getattr(engine, "emit_state", None)
        if callable(emit_state):
            await emit_state()
    except Exception as broadcast_error:
        logger.error("Failed to broadcast task failure state for %s: %s", label, type(broadcast_error).__name__)
    try:
        save_snapshot = getattr(engine, "_maybe_snapshot", None)
        if callable(save_snapshot):
            await save_snapshot()
    except Exception as snapshot_error:
        logger.error("Failed to save task failure state for %s: %s", label, type(snapshot_error).__name__)
