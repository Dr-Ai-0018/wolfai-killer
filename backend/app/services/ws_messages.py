"""
WebSocket 连接初始化与消息处理辅助逻辑。

入站消息约定（前端送给后端）：
- {"type": "authenticate", "seat_secret": "..."} → 仅作为连接首帧，由路由消费
- {"type": "ping"}                     → {"event": "pong"}
- {"type": "action", "data": {...}}    → {"event": "action_received", "data": {"success": bool}}

任何 malformed 入站（非 dict / 缺 type / type 不是字符串 / 未知 type）→
返回 {"event": "error", "data": {"message": ...}}，永不抛异常打挂 WS 连接（#19）。
"""

from typing import Any, Dict, Optional

from app.domain.action_pipeline import ActionSource
from app.services.visible_state import build_private_player_view, build_visible_state_for_seat


def build_terminal_error_payload(code: str, message: str) -> Dict[str, Any]:
    """构建握手级 terminal error；不得包含客户端提交的凭据。"""
    return {"event": "error", "data": {"code": code, "message": message}}


def extract_authentication_secret(data: Any) -> Optional[str]:
    """从 WebSocket 首帧提取座位凭据，不记录、不回显原值。"""
    if not isinstance(data, dict) or data.get("type") != "authenticate":
        return None
    secret = data.get("seat_secret")
    if not isinstance(secret, str) or not secret.strip():
        return None
    return secret


def build_connected_payload(engine: Any, seat: int, player: Any) -> Dict[str, Any]:
    """构建 websocket 连接成功后的初始化载荷。"""
    controller = getattr(player, "controller", None)
    controller_value = getattr(
        controller,
        "value",
        "human" if getattr(player, "is_human", False) else "ai",
    )
    return {
        "event": "connected",
        "data": {
            "seat": seat,
            "controller": controller_value,
            "role": build_private_player_view(engine, seat),
            "game_state": build_visible_state_for_seat(engine, seat),
        },
    }


def build_missing_game_payload() -> Dict[str, Any]:
    """构建对局不存在时的错误消息。"""
    return build_terminal_error_payload("game_not_found", "未找到该对局")


def build_authentication_required_payload() -> Dict[str, Any]:
    """构建缺失/畸形首帧鉴权错误。"""
    return build_terminal_error_payload("authentication_required", "请先完成座位鉴权")


def build_invalid_seat_secret_payload() -> Dict[str, Any]:
    """构建座位凭据无效错误。"""
    return build_terminal_error_payload("invalid_seat_secret", "座位凭据无效")


def build_error_payload(message: str) -> Dict[str, Any]:
    """malformed / 未知消息时的错误响应。客户端可据此做 UI 提示或丢弃。"""
    return {"event": "error", "data": {"message": message}}


def handle_websocket_message(engine: Any, seat: int, data: Any) -> Optional[Dict[str, Any]]:
    """处理单条 websocket 入站消息，返回需要回发给该客户端的消息或 None。

    防御性校验：任何 schema 不符直接返回 error 事件，绝不抛异常——
    WS 连接被一条脏 payload 干断会让真人玩家莫名其妙断线。
    """
    if not isinstance(data, dict):
        return build_error_payload("WebSocket payload 必须是 JSON 对象")

    message_type = data.get("type")
    if not isinstance(message_type, str):
        return build_error_payload("消息缺少 type 字段或类型错误")

    if message_type == "ping":
        return {"event": "pong", "data": {}}

    if message_type == "action":
        action_data = data.get("data", {})
        if not isinstance(action_data, dict):
            return build_error_payload("action.data 必须是对象")
        # 运输层只校验消息 schema，不根据当前待办状态预过滤。
        # 所有格式合法的 action 都进入统一校验，确保 no_pending_action、
        # actor_not_waiting、stale_phase、duplicate_action 等稳定回执可达。
        result = engine.submit_human_action(
            seat,
            action_data,
            action_type=data.get("action_type") or getattr(engine, "human_action_type", None),
            source=ActionSource.HUMAN_WS,
            phase_id=data.get("phase_id"),
        )
        response = result.to_response() if callable(getattr(result, "to_response", None)) else {"success": bool(result)}
        return {"event": "action_received", "data": response}

    return build_error_payload(f"未知消息类型：{message_type}")
