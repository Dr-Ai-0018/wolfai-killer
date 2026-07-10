"""后台 engine 协程的统一调度入口。

直接 `asyncio.create_task(engine.start())` 会让异常默默丢进 event loop —
玩家端只会看到对局卡死、没有任何错误反馈。本模块把 done callback 标准化：
- 异常写入 logger（traceback）
- engine.add_log 一条 task_failure 私密日志
- 通过 engine.emit 广播 task_error，前端可挂横幅
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Coroutine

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
        "Background task %s failed",
        name,
        exc_info=(type(exc), exc, exc.__traceback__),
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
        "Engine task %s failed",
        label,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    try:
        engine.add_log(
            "task_failure",
            f"后台任务 {label} 异常：{type(exc).__name__}: {exc}",
            is_public=False,
            meta={
                "label": label,
                "error_type": type(exc).__name__,
                "error": str(exc),
            },
        )
    except Exception:
        logger.exception("Failed to write task_failure log for %s", label)

    broadcast = getattr(engine, "broadcast", None)
    if broadcast is None:
        return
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
                "message": str(exc),
            },
        )
    except Exception:
        logger.exception("Failed to broadcast task_error for %s", label)
