"""In-game AI seat takeover and release operations."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from typing import Any, Dict, Optional, Tuple

from app.domain.engine import Controller
from app.services.seat_access import mint_seat_secret
from app.services.visible_state import build_private_player_view


TakeoverResult = Tuple[int, Dict[str, Any]]


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _failure(status_code: int, code: str, detail: Optional[str] = None) -> TakeoverResult:
    payload: Dict[str, Any] = {"ok": False, "code": code}
    if detail:
        payload["detail"] = detail
    return status_code, payload


def _takeover_log_entry(
    engine: Any,
    seat: int,
    action: str,
    from_controller: Controller,
    to_controller: Controller,
    actor_prev_seat: Optional[int],
) -> Dict[str, Any]:
    return {
        "seat": seat,
        "action": action,
        "from_controller": from_controller.value,
        "to_controller": to_controller.value,
        "actor_prev_seat": actor_prev_seat,
        "phase": engine.phase.value,
        "day_count": engine.day_count,
        "night_count": engine.night_count,
        "at": _utc_now_iso(),
    }


def _latest_actor_prev_seat(engine: Any, seat: int) -> Optional[int]:
    for entry in reversed(engine.takeover_log):
        if entry.get("seat") == seat and entry.get("action") == "takeover":
            return entry.get("actor_prev_seat")
    return None


async def takeover_seat(
    engine: Any,
    target_seat: int,
    password: str = "",
    my_dead_seat: Optional[int] = None,
) -> TakeoverResult:
    async with engine.takeover_lock:
        if engine.god_mode_password and not secrets.compare_digest(password, engine.god_mode_password):
            return _failure(403, "bad_password")

        target = engine.players.get(target_seat)
        if target is None:
            return _failure(404, "invalid_target", "座位不存在")
        if not target.alive:
            return _failure(422, "invalid_target", "该座位已阵亡")
        if target.initial_is_human:
            return _failure(422, "invalid_target", "该座位是真人原座")
        if my_dead_seat is not None and my_dead_seat == target_seat:
            return _failure(422, "invalid_target", "不能接管自己刚死的那座")
        if target.controller != Controller.AI:
            return _failure(409, "seat_taken", f"座位 {target_seat} 已被其他玩家接管")

        target.controller = Controller.HUMAN_TAKEOVER
        if target_seat not in engine.seat_secrets:
            engine.seat_secrets[target_seat] = mint_seat_secret(engine.seat_secrets.values())

        role = build_private_player_view(engine, target_seat)
        engine.takeover_log.append(
            _takeover_log_entry(
                engine,
                target_seat,
                "takeover",
                Controller.AI,
                Controller.HUMAN_TAKEOVER,
                my_dead_seat,
            )
        )
        await engine.emit(
            "controller_changed",
            {
                "seat": target_seat,
                "controller": Controller.HUMAN_TAKEOVER.value,
                "role": role,
            },
            to_seat=target_seat,
        )
        await engine._maybe_snapshot()

        return 200, {
            "ok": True,
            "seat": target_seat,
            "role": role,
            "controller": Controller.HUMAN_TAKEOVER.value,
            "seat_secret": engine.seat_secrets[target_seat],
            "ws_url": f"/ws/{engine.game_id}/{target_seat}",
        }


async def release_seat(engine: Any, seat: int) -> TakeoverResult:
    async with engine.takeover_lock:
        target = engine.players.get(seat)
        if target is None:
            return _failure(404, "invalid_target", "座位不存在")
        if target.controller != Controller.HUMAN_TAKEOVER:
            return _failure(409, "not_takeover", "该座位不是接管态")

        actor_prev_seat = _latest_actor_prev_seat(engine, seat)
        target.controller = Controller.AI
        engine.seat_secrets.pop(seat, None)
        engine.takeover_log.append(
            _takeover_log_entry(
                engine,
                seat,
                "release",
                Controller.HUMAN_TAKEOVER,
                Controller.AI,
                actor_prev_seat,
            )
        )
        await engine.emit(
            "controller_changed",
            {"seat": seat, "controller": Controller.AI.value},
            to_seat=seat,
        )
        await engine._maybe_snapshot()
        return 200, {"ok": True, "seat": seat, "controller": Controller.AI.value}


def build_takeover_log_payload(engine: Any, offset: int, limit: int) -> Dict[str, Any]:
    return {
        "logs": engine.takeover_log[offset:offset + limit],
        "total": len(engine.takeover_log),
    }
