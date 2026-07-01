"""
真人玩家行动等待与提交流程辅助。
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict


async def wait_for_human_action(
    engine: Any,
    seat: int,
    action_type: str,
    options: Dict[str, Any],
    timeout: int = 120,
) -> Any:
    engine.waiting_for_human = seat
    engine.human_action_type = action_type
    engine.human_action_options = options
    engine.human_response = None
    engine.human_response_event.clear()

    await engine.emit_state()
    await engine.emit(
        "action_required",
        {
            "seat": seat,
            "action_type": action_type,
            "options": options,
            "timeout": timeout,
        },
        to_seat=seat,
    )

    deadline = timeout
    while deadline > 0:
        if engine.phase.value == "ended":
            raise asyncio.CancelledError()
        if engine.paused:
            await asyncio.sleep(1)
            continue
        try:
            await asyncio.wait_for(engine.human_response_event.wait(), timeout=1)
            if engine.phase.value == "ended":
                raise asyncio.CancelledError()
            response = engine.human_response
            break
        except asyncio.TimeoutError:
            deadline -= 1
    else:
        response = None
        engine.add_log("system", f"{seat}号玩家超时，自动跳过", seat=seat)

    if engine.waiting_for_human == seat and engine.human_action_type == action_type:
        engine.waiting_for_human = None
        engine.human_action_type = None
        engine.human_action_options = {}
        await engine.emit_state()
    return response


def submit_human_action_response(engine: Any, seat: int, action_data: Any) -> bool:
    if engine.waiting_for_human != seat:
        return False
    engine.human_response = action_data
    engine.human_response_event.set()
    return True
