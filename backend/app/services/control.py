"""
对局控制接口辅助逻辑。
"""

from typing import Any, Dict

from app.domain.action_pipeline import ActionSource


def build_success_response(message: str) -> Dict[str, Any]:
    """构建统一成功响应。"""
    return {"success": True, "message": message}


def submit_waiting_human_action(
    engine: Any,
    action_data: Any,
    *,
    actor_seat: int | None = None,
    action_type: str | None = None,
    source: ActionSource = ActionSource.HUMAN_REST,
    phase_id: str | None = None,
) -> Dict[str, Any]:
    """提交等待中的真人操作，供 REST fallback 使用。"""
    resolved_seat = actor_seat if actor_seat is not None else engine.waiting_for_human
    if resolved_seat is not None:
        result = engine.submit_human_action(
            resolved_seat,
            action_data,
            action_type=action_type or getattr(engine, "human_action_type", None),
            source=source,
            phase_id=phase_id,
        )
        if callable(getattr(result, "to_response", None)):
            return result.to_response()
        return {"success": bool(result)}
    return {"success": False, "message": "当前没有待提交的玩家操作"}
