"""对局暂停、终止与可恢复等待的统一守卫。"""

from __future__ import annotations

import asyncio
from typing import Any


def phase_value(engine: Any) -> str:
    phase = getattr(engine, "phase", "")
    return str(getattr(phase, "value", phase))


def game_has_ended(engine: Any) -> bool:
    return phase_value(engine) == "ended"


async def wait_if_paused_or_ended(engine: Any, *, poll_interval: float = 0.05) -> None:
    """暂停时等待恢复；对局结束时以 cancellation 语义退出当前流程。"""

    interval = max(0.01, float(poll_interval))
    while bool(getattr(engine, "paused", False)):
        if game_has_ended(engine):
            raise asyncio.CancelledError()
        await asyncio.sleep(interval)
    if game_has_ended(engine):
        raise asyncio.CancelledError()


async def resumable_sleep(
    engine: Any,
    duration: float,
    *,
    poll_interval: float = 0.05,
) -> None:
    """仅在对局实际运行时消耗时长；暂停时间不计入动画/混淆延时。"""

    remaining = max(0.0, float(duration))
    interval = max(0.01, float(poll_interval))
    while remaining > 0:
        await wait_if_paused_or_ended(engine, poll_interval=interval)
        slice_seconds = min(interval, remaining)
        await asyncio.sleep(slice_seconds)
        remaining -= slice_seconds
    await wait_if_paused_or_ended(engine, poll_interval=interval)


async def wait_for_resumable_event(
    engine: Any,
    event: Any,
    timeout: float,
    *,
    poll_interval: float = 0.05,
) -> bool:
    """等待事件且只在非暂停期间扣减 timeout。"""

    remaining = max(0.0, float(timeout))
    loop = asyncio.get_running_loop()
    interval = max(0.01, float(poll_interval))
    while remaining > 0:
        await wait_if_paused_or_ended(engine, poll_interval=interval)
        if event.is_set():
            return True
        slice_seconds = min(interval, remaining)
        started = loop.time()
        try:
            await asyncio.wait_for(event.wait(), timeout=slice_seconds)
            return True
        except TimeoutError:
            remaining -= max(0.0, loop.time() - started)
    await wait_if_paused_or_ended(engine, poll_interval=interval)
    return bool(event.is_set())
