"""统一对局行动契约与校验入口。

当前第一阶段先收口真人 REST / WebSocket 提交。AI、超时和系统行动沿用
同一 schema/source 枚举，后续迁移时不再另造旁路。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Mapping, Optional


class ActionSource(str, Enum):
    HUMAN_WS = "human_ws"
    HUMAN_REST = "human_rest"
    AI = "ai"
    TIMEOUT = "timeout"
    SYSTEM = "system"


@dataclass(frozen=True)
class GameAction:
    actor_seat: int
    action_type: str
    payload: Dict[str, Any]
    source: ActionSource
    phase_id: Optional[str] = None


@dataclass(frozen=True)
class ActionValidationResult:
    accepted: bool
    code: str
    message: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return self.accepted

    def to_response(self) -> Dict[str, Any]:
        response: Dict[str, Any] = {"success": self.accepted}
        if not self.accepted:
            response["code"] = self.code
            response["message"] = self.message
        return response


_HUMAN_SOURCES = {ActionSource.HUMAN_WS, ActionSource.HUMAN_REST}
_DEAD_ACTOR_ACTIONS = {"hunter", "wolf_king", "scapegoat"}
_REQUIRED_TARGET_ACTIONS = {
    "guard",
    "seer",
    "fox",
    "wolf",
    "vote",
    "wild_child",
}
_OPTIONAL_TARGET_ACTIONS = {"witch_poison", "beauty", "hunter", "wolf_king"}


def begin_pending_human_action(engine: Any, action_type: str) -> str:
    """为一次真人等待生成稳定、可持久化的 phase id。"""
    sequence = int(getattr(engine, "human_action_sequence", 0) or 0) + 1
    engine.human_action_sequence = sequence
    phase = getattr(getattr(engine, "phase", None), "value", getattr(engine, "phase", "unknown"))
    phase_id = ":".join(
        [
            str(phase or "unknown"),
            str(int(getattr(engine, "day_count", 0) or 0)),
            str(int(getattr(engine, "night_count", 0) or 0)),
            str(action_type),
            str(sequence),
        ]
    )
    engine.human_action_phase_id = phase_id
    return phase_id


def _reject(code: str, message: str) -> ActionValidationResult:
    return ActionValidationResult(False, code, message)


def _coerce_seat(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    try:
        seat = int(value)
    except (TypeError, ValueError):
        return None
    return seat if seat > 0 else None


def _candidate_set(options: Mapping[str, Any], key: str = "candidates") -> set[int]:
    candidates: set[int] = set()
    for value in options.get(key, []) or []:
        seat = _coerce_seat(value)
        if seat is not None:
            candidates.add(seat)
    return candidates


def _is_candidate_allowed(options: Mapping[str, Any], seat: int, key: str = "candidates") -> bool:
    if key not in options:
        return True
    return seat in _candidate_set(options, key)


def _validate_target_payload(
    action_type: str,
    payload: Dict[str, Any],
    options: Mapping[str, Any],
) -> ActionValidationResult:
    target = payload.get("target")
    required = action_type in _REQUIRED_TARGET_ACTIONS
    optional = action_type in _OPTIONAL_TARGET_ACTIONS
    if not required and not optional:
        return ActionValidationResult(True, "ok", payload=payload)
    if target is None:
        if required:
            return _reject("target_required", "该行动必须选择目标")
        return ActionValidationResult(True, "ok", payload=payload)

    normalized_target = _coerce_seat(target)
    if normalized_target is None:
        return _reject("invalid_target", "目标座位格式无效")
    if not _is_candidate_allowed(options, normalized_target):
        return _reject("target_not_allowed", "目标不在当前合法候选范围内")
    normalized = dict(payload)
    normalized["target"] = normalized_target
    return ActionValidationResult(True, "ok", payload=normalized)


def _validate_payload(
    action_type: str,
    payload: Dict[str, Any],
    options: Mapping[str, Any],
) -> ActionValidationResult:
    if action_type == "speech":
        if payload.get("self_explode") is True:
            target = _coerce_seat(payload.get("target"))
            if target is None or not _is_candidate_allowed(options, target, "self_explode_candidates"):
                return _reject("target_not_allowed", "白狼王自爆目标无效")
            normalized = dict(payload)
            normalized["target"] = target
            return ActionValidationResult(True, "ok", payload=normalized)
        if not isinstance(payload.get("content"), str):
            return _reject("content_required", "发言内容必须是字符串")
        return ActionValidationResult(True, "ok", payload=dict(payload))

    if action_type == "cupid":
        raw_pair = payload.get("pair")
        if not isinstance(raw_pair, list) or len(raw_pair) != 2:
            return _reject("pair_required", "丘比特必须选择两个座位")
        pair = [_coerce_seat(value) for value in raw_pair]
        if None in pair or len(set(pair)) != 2:
            return _reject("invalid_pair", "情侣座位必须是两个不同的有效座位")
        if any(not _is_candidate_allowed(options, seat) for seat in pair):
            return _reject("target_not_allowed", "情侣目标不在当前合法候选范围内")
        normalized = dict(payload)
        normalized["pair"] = pair
        return ActionValidationResult(True, "ok", payload=normalized)

    if action_type == "scapegoat":
        raw_voters = payload.get("allowed_voters")
        if not isinstance(raw_voters, list) or not raw_voters:
            return _reject("allowed_voters_required", "替罪羊必须至少指定一个投票座位")
        voters: list[int] = []
        for value in raw_voters:
            seat = _coerce_seat(value)
            if seat is None or not _is_candidate_allowed(options, seat):
                return _reject("target_not_allowed", "指定投票座位不在合法候选范围内")
            if seat not in voters:
                voters.append(seat)
        normalized = dict(payload)
        normalized["allowed_voters"] = voters
        return ActionValidationResult(True, "ok", payload=normalized)

    if action_type == "witch_heal":
        if not isinstance(payload.get("use_heal"), bool):
            return _reject("use_heal_required", "女巫解药行动必须明确是否使用解药")
        return ActionValidationResult(True, "ok", payload=dict(payload))

    return _validate_target_payload(action_type, payload, options)


def validate_action(engine: Any, action: GameAction) -> ActionValidationResult:
    """校验一次行动是否与当前真人等待契约一致。"""
    phase = getattr(getattr(engine, "phase", None), "value", getattr(engine, "phase", None))
    if phase == "ended":
        return _reject("game_ended", "对局已经结束")
    if bool(getattr(engine, "paused", False)):
        return _reject("game_paused", "对局暂停期间不能提交行动")
    if not isinstance(action.payload, dict):
        return _reject("invalid_payload", "行动 payload 必须是对象")

    waiting_seat = getattr(engine, "waiting_for_human", None)
    pending_type = getattr(engine, "human_action_type", None)
    if waiting_seat is None or not pending_type:
        return _reject("no_pending_action", "当前没有待提交的玩家操作")
    if int(waiting_seat) != int(action.actor_seat):
        return _reject("actor_not_waiting", "当前不是该座位的行动时机")
    if str(pending_type) != str(action.action_type):
        return _reject("action_type_mismatch", "行动类型与当前待办不匹配")

    expected_phase_id = getattr(engine, "human_action_phase_id", None)
    if action.phase_id and expected_phase_id and action.phase_id != expected_phase_id:
        return _reject("stale_phase", "该行动属于已经推进的旧阶段")

    event = getattr(engine, "human_response_event", None)
    if getattr(engine, "human_response", None) is not None or (
        event is not None and callable(getattr(event, "is_set", None)) and event.is_set()
    ):
        return _reject("duplicate_action", "当前阶段已经提交过行动")

    players = getattr(engine, "players", None)
    if isinstance(players, Mapping):
        player = players.get(int(action.actor_seat))
        if player is None:
            return _reject("actor_not_found", "行动座位不存在")
        if not bool(getattr(player, "alive", True)) and action.action_type not in _DEAD_ACTOR_ACTIONS:
            return _reject("actor_dead", "死亡玩家不能提交该行动")
        if action.source in _HUMAN_SOURCES and hasattr(player, "is_human") and not player.is_human:
            return _reject("actor_not_human", "该座位当前不由真人控制")

    return _validate_payload(action.action_type, dict(action.payload), getattr(engine, "human_action_options", {}) or {})


def submit_validated_action(engine: Any, action: GameAction) -> ActionValidationResult:
    result = validate_action(engine, action)
    if not result:
        return result
    engine.human_response = dict(result.payload)
    engine.human_response_event.set()
    return result
