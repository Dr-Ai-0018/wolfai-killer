"""Seat-aware public/private state builders for normal player channels."""

from __future__ import annotations

from typing import Any, Dict, Optional

from app.domain.lovers import build_lover_private_payload
from app.domain.log_audience import filter_logs_for_viewer


def _phase_value(engine: Any) -> str:
    phase = getattr(engine, "phase", "waiting")
    return str(getattr(phase, "value", phase))


def build_public_players(engine: Any) -> list[Dict[str, Any]]:
    """Return the explicit public projection for every player."""
    return [player.to_public_dict() for player in getattr(engine, "players", {}).values()]


def build_private_player_view(engine: Any, seat: int) -> Dict[str, Any]:
    """Return only the authenticated seat's private role projection."""
    player = getattr(engine, "players", {}).get(seat)
    if player is None:
        raise KeyError(seat)
    data = player.to_private_dict(engine.players)
    data.pop("lover", None)
    data.pop("lover_role", None)
    data.pop("lover_hidden", None)
    data.update(
        build_lover_private_payload(
            player,
            engine.players,
            getattr(engine, "config", {}),
        )
    )
    return data


def _observer_dead_seats(engine: Any) -> set[int]:
    seats = {int(value) for value in (getattr(engine, "observer_dead_seats", ()) or ())}
    for seat, player in getattr(engine, "players", {}).items():
        controller = getattr(getattr(player, "controller", None), "value", None)
        if controller == "observer_dead":
            seats.add(int(seat))
    return seats


def build_visible_state_for_seat(engine: Any, seat: Optional[int]) -> Dict[str, Any]:
    """Build a whitelist game-state projection for one seat or a public observer.

    ``seat=None`` is the unauthenticated/public REST view. Pending action details
    are included only for the seat currently expected to act; other seats still
    receive the public waiting seat so the table can show whose turn it is.
    """
    players = getattr(engine, "players", {})
    observer_dead_seats = _observer_dead_seats(engine)
    viewer_mode = "public" if seat is None else "afterlife" if seat in observer_dead_seats else "player"
    phase_value = _phase_value(engine)
    waiting_for_human = getattr(engine, "waiting_for_human", None)
    owns_pending = waiting_for_human == seat and (
        viewer_mode == "player"
        or (viewer_mode == "afterlife" and getattr(engine, "human_action_type", None) in {"last_words", "scapegoat"})
    )
    # 夜间不能让旁观者或其他座位从“轮到谁操作”反推出角色座位。
    # 通用主持词不含座位或行动结果，继续按桌面阶段广播；待操作者才收到完整 action contract。
    hide_night_action_progress = phase_value == "night" and not owns_pending
    logs = filter_logs_for_viewer(
        getattr(engine, "logs", []),
        seat=seat,
        observer_dead_seats=observer_dead_seats,
    )[-50:]
    get_alive_seats = getattr(engine, "get_alive_seats", None)
    alive_seats = (
        list(get_alive_seats())
        if callable(get_alive_seats)
        else [player_seat for player_seat, player in players.items() if getattr(player, "alive", False)]
    )
    build_day_summary = getattr(engine, "build_day_summary", None)
    day_summary = build_day_summary() if callable(build_day_summary) else {}

    return {
        "game_id": getattr(engine, "game_id", None),
        "phase": phase_value,
        "day_count": getattr(engine, "day_count", 0),
        "night_count": getattr(engine, "night_count", 0),
        "paused": bool(getattr(engine, "paused", False)),
        "task_failed": bool(getattr(engine, "task_failed", False)),
        "winner": getattr(engine, "winner", None),
        "end_reason": getattr(engine, "end_reason", None),
        "viewer_mode": viewer_mode,
        "players": build_public_players(engine),
        "alive_seats": alive_seats,
        "logs": logs,
        "waiting_for_human": None if hide_night_action_progress else waiting_for_human,
        "human_action_type": getattr(engine, "human_action_type", None) if owns_pending else None,
        "human_action_options": dict(getattr(engine, "human_action_options", {}) or {}) if owns_pending else {},
        "human_action_phase_id": getattr(engine, "human_action_phase_id", None) if owns_pending else None,
        "current_action_role": getattr(engine, "current_action_role", None),
        "current_action_message": getattr(engine, "current_action_message", None),
        "day_summary": day_summary,
        "god_mode_enabled": getattr(engine, "god_mode_password", None) is not None,
    }
