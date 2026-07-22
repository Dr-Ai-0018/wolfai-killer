"""
真人玩家行动等待与提交流程辅助。
"""

from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional

from app.domain.action_pipeline import (
    ActionSource,
    ActionValidationResult,
    GameAction,
    begin_pending_human_action,
    submit_validated_action,
    validate_action_with_audit,
)


async def wait_for_human_action(
    engine: Any,
    seat: int,
    action_type: str,
    options: Dict[str, Any],
    timeout: int = 120,
) -> Any:
    action_options = dict(options)
    timeout_log_message = action_options.pop("_timeout_log_message", None)
    phase_id = begin_pending_human_action(engine, action_type)
    engine.waiting_for_human = seat
    engine.human_action_type = action_type
    engine.human_action_options = action_options
    engine.human_response = None
    engine.human_response_event.clear()

    await engine.emit_state()
    await engine.emit(
        "action_required",
        {
            "seat": seat,
            "action_type": action_type,
            "phase_id": phase_id,
            "options": action_options,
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
        validate_action_with_audit(
            engine,
            GameAction(
                actor_seat=int(seat),
                action_type=str(action_type),
                payload={},
                source=ActionSource.TIMEOUT,
                phase_id=phase_id,
            ),
        )
        # timeout 的统一行动只用于规则校验与审计；对现有角色解析层仍返回 None，
        # 保持“自动跳过”的既有语义。
        response = None
        message = (
            timeout_log_message
            if isinstance(timeout_log_message, str)
            else f"{seat}号玩家超时，自动跳过"
        )
        engine.add_log("system", message, seat=seat)

    if engine.waiting_for_human == seat and engine.human_action_type == action_type:
        engine.waiting_for_human = None
        engine.human_action_type = None
        engine.human_action_options = {}
        engine.human_action_phase_id = None
        await engine.emit_state()
    return response


def submit_human_action_response(
    engine: Any,
    seat: int,
    action_data: Any,
    *,
    action_type: Optional[str] = None,
    source: ActionSource = ActionSource.HUMAN_WS,
    phase_id: Optional[str] = None,
) -> ActionValidationResult:
    resolved_type = action_type or getattr(engine, "human_action_type", None) or ""
    payload = action_data if isinstance(action_data, dict) else action_data
    return submit_validated_action(
        engine,
        GameAction(
            actor_seat=int(seat),
            action_type=str(resolved_type),
            payload=payload,
            source=source,
            phase_id=phase_id,
        ),
    )
