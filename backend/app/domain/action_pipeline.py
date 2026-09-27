"""统一对局行动契约与校验入口。

真人 REST / WebSocket 与当前角色 AI / timeout 行动已统一接入；
尚未支持的自动行动会明确拒绝，避免另造可信旁路。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Mapping, Optional

from app.domain.catalog import Camp, Role
from app.domain.log_audience import LogAudienceType
from app.domain.lovers import forbidden_lover_vote_targets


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
_DEAD_ACTOR_ACTIONS = {"hunter", "wolf_king", "scapegoat", "last_words"}
_REQUIRED_TARGET_ACTIONS = {
    "guard",
    "seer",
    "fox",
    "wolf",
    "vote",
    "wild_child",
    "white_wolf_explode",
}
_OPTIONAL_TARGET_ACTIONS = {"witch_poison", "beauty", "hunter", "wolf_king"}
_AUTOMATIC_ACTION_PHASES = {
    "cupid": "night",
    "guard": "night",
    "seer": "night",
    "fox": "night",
    "wolf": "night",
    "beauty": "night",
    "wild_child": "night",
    "witch_heal": "night",
    "witch_poison": "night",
    "hunter": {"night", "day", "vote"},
    "wolf_king": {"night", "day", "vote"},
    "white_wolf_explode": "day",
    "speech": "day",
    "last_words": "vote",
    "vote": "vote",
    "scapegoat": "vote",
}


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


def begin_automatic_action(engine: Any, actor_seat: int, action_type: str) -> str:
    """为 AI / system 决策生成可审计的 phase id。"""
    sequence = int(getattr(engine, "automatic_action_sequence", 0) or 0) + 1
    engine.automatic_action_sequence = sequence
    phase = getattr(getattr(engine, "phase", None), "value", getattr(engine, "phase", "unknown"))
    return ":".join(
        [
            str(phase or "unknown"),
            str(int(getattr(engine, "day_count", 0) or 0)),
            str(int(getattr(engine, "night_count", 0) or 0)),
            str(action_type),
            str(int(actor_seat)),
            str(sequence),
        ]
    )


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
    source: ActionSource,
) -> ActionValidationResult:
    if source == ActionSource.TIMEOUT and not payload:
        return ActionValidationResult(True, "ok", payload={})
    if action_type == "wolf" and payload.get("skip") is True:
        if not bool(options.get("allow_skip", False)):
            return _reject("skip_not_allowed", "当前规则不允许狼队主动空刀")
        return ActionValidationResult(True, "ok", payload={"skip": True})
    if action_type in {"speech", "last_words"}:
        if action_type == "speech" and payload.get("self_explode") is True:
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


def _automatic_action_options(engine: Any, action: GameAction, player: Any) -> ActionValidationResult:
    expected_phase = _AUTOMATIC_ACTION_PHASES.get(action.action_type)
    phase = getattr(getattr(engine, "phase", None), "value", getattr(engine, "phase", None))
    if expected_phase is None:
        return _reject("unsupported_automatic_action", "该自动行动尚未接入统一校验")
    expected_phases = {expected_phase} if isinstance(expected_phase, str) else set(expected_phase)
    if phase not in expected_phases:
        return _reject("phase_mismatch", "行动类型与当前对局阶段不匹配")

    if action.action_type == "guard":
        if player.role != Role.GUARD:
            return _reject("role_not_allowed", "只有守卫可以提交守护行动")
        candidates = [seat for seat in engine.get_alive_seats() if seat != player.guard_last_target]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    if action.action_type == "wolf":
        if player.camp != Camp.WOLF:
            return _reject("role_not_allowed", "只有狼人阵营可以提交狼刀行动")
        candidates = [seat for seat in engine.get_alive_seats() if engine.players[seat].camp != Camp.WOLF]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    if action.action_type == "seer":
        if player.role != Role.SEER:
            return _reject("role_not_allowed", "只有预言家可以提交查验行动")
        known_results = getattr(player, "seer_results", {}) or {}
        candidates = [
            seat
            for seat in engine.get_alive_seats()
            if seat != action.actor_seat and seat not in known_results
        ]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    if action.action_type == "fox":
        if player.role != Role.FOX:
            return _reject("role_not_allowed", "只有狐狸可以提交嗅探行动")
        if not bool(getattr(player, "fox_power_active", False)):
            return _reject("ability_unavailable", "狐狸的嗅探能力当前不可用")
        return ActionValidationResult(True, "ok", payload={"candidates": engine.get_alive_seats()})

    if action.action_type == "beauty":
        if player.role != Role.BEAUTY:
            return _reject("role_not_allowed", "只有狼美人可以提交魅惑行动")
        last_target = getattr(player, "charm_target", None)
        candidates = [
            seat
            for seat in engine.get_alive_seats()
            if seat != action.actor_seat and seat != last_target
        ]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    if action.action_type == "wild_child":
        if player.role != Role.WILD_CHILD:
            return _reject("role_not_allowed", "只有野孩子可以选择榜样")
        if getattr(player, "idol", None) is not None:
            return _reject("ability_unavailable", "野孩子已经选择过榜样")
        candidates = [seat for seat in engine.get_alive_seats() if seat != action.actor_seat]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    if action.action_type == "scapegoat":
        if player.role != Role.SCAPEGOAT:
            return _reject("role_not_allowed", "只有替罪羊可以指定下一轮投票座位")
        candidates = [seat for seat in engine.get_alive_seats() if seat != action.actor_seat]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    if action.action_type == "hunter":
        if player.role != Role.HUNTER:
            return _reject("role_not_allowed", "只有猎人可以提交开枪行动")
        candidates = [seat for seat in engine.get_alive_seats() if seat != action.actor_seat]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    if action.action_type == "wolf_king":
        if player.role != Role.WOLF_KING:
            return _reject("role_not_allowed", "只有狼王可以提交开枪行动")
        candidates = [seat for seat in engine.get_alive_seats() if seat != action.actor_seat]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    if action.action_type == "white_wolf_explode":
        if player.role != Role.WHITE_WOLF:
            return _reject("role_not_allowed", "只有白狼王可以提交自爆行动")
        candidates = [seat for seat in engine.get_alive_seats() if seat != action.actor_seat]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    if action.action_type in {"speech", "last_words"}:
        return ActionValidationResult(True, "ok", payload={})

    if action.action_type == "vote":
        if not bool(getattr(player, "can_vote", True)):
            return _reject("actor_cannot_vote", "该座位当前没有投票权")
        configured = getattr(engine, "current_vote_candidates", None)
        if configured is not None:
            candidates = list(configured)
        else:
            forbidden = forbidden_lover_vote_targets(
                player,
                getattr(engine, "players", {}),
                getattr(engine, "config", {}),
            )
            candidates = [
                seat
                for seat in engine.get_alive_seats()
                if seat != action.actor_seat and seat not in forbidden
            ]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    if action.action_type == "cupid":
        if player.role != Role.CUPID:
            return _reject("role_not_allowed", "只有丘比特可以提交配对行动")
        return ActionValidationResult(True, "ok", payload={"candidates": engine.get_alive_seats()})

    if action.action_type == "witch_heal":
        if player.role != Role.WITCH or not bool(getattr(player, "has_heal", False)):
            return _reject("ability_unavailable", "当前女巫没有可用解药")
        if not getattr(engine, "night_kill_target", None):
            return _reject("ability_unavailable", "当前没有可解救的狼刀目标")
        return ActionValidationResult(True, "ok", payload={"victim": engine.night_kill_target})

    if action.action_type == "witch_poison":
        if player.role != Role.WITCH or not bool(getattr(player, "has_poison", False)):
            return _reject("ability_unavailable", "当前女巫没有可用毒药")
        candidates = [seat for seat in engine.get_alive_seats() if seat != player.seat]
        return ActionValidationResult(True, "ok", payload={"candidates": candidates})

    return _reject("unsupported_automatic_action", "该自动行动尚未接入统一校验")


def validate_action(engine: Any, action: GameAction) -> ActionValidationResult:
    """统一校验真人待办、AI 决策与 timeout fallback。"""
    phase = getattr(getattr(engine, "phase", None), "value", getattr(engine, "phase", None))
    if phase == "ended":
        return _reject("game_ended", "对局已经结束")
    if bool(getattr(engine, "paused", False)):
        return _reject("game_paused", "对局暂停期间不能提交行动")
    if not isinstance(action.payload, dict):
        return _reject("invalid_payload", "行动 payload 必须是对象")

    players = getattr(engine, "players", None)
    player = players.get(int(action.actor_seat)) if isinstance(players, Mapping) else None
    if isinstance(players, Mapping) and player is None:
        return _reject("actor_not_found", "行动座位不存在")
    if player is not None:
        if action.action_type == "last_words" and bool(getattr(player, "alive", True)):
            return _reject("actor_alive", "只有被投票出局的玩家可以留遗言")
        if not bool(getattr(player, "alive", True)) and action.action_type not in _DEAD_ACTOR_ACTIONS:
            return _reject("actor_dead", "死亡玩家不能提交该行动")
        is_dead_speaker = (
            action.action_type in {"last_words", "scapegoat"}
            and not player.alive
            and getattr(getattr(player, "controller", None), "value", None) == "observer_dead"
        )
        if action.source in _HUMAN_SOURCES and hasattr(player, "is_human") and not (player.is_human or is_dead_speaker):
            return _reject("actor_not_human", "该座位当前不由真人控制")
        if action.source == ActionSource.AI and hasattr(player, "is_human") and player.is_human:
            return _reject("actor_not_ai", "真人控制的座位不能伪装成 AI 行动")

    waiting_seat = getattr(engine, "waiting_for_human", None)
    pending_type = getattr(engine, "human_action_type", None)
    pending_timeout = action.source == ActionSource.TIMEOUT and waiting_seat is not None and bool(pending_type)

    if action.source in _HUMAN_SOURCES or pending_timeout:
        if waiting_seat is None or not pending_type:
            return _reject("no_pending_action", "当前没有待提交的玩家操作")
        if int(waiting_seat) != int(action.actor_seat):
            return _reject("actor_not_waiting", "当前不是该座位的行动时机")
        if str(pending_type) != str(action.action_type):
            return _reject("action_type_mismatch", "行动类型与当前待办不匹配")

        expected_phase_id = getattr(engine, "human_action_phase_id", None)
        if action.source in _HUMAN_SOURCES and (
            not isinstance(action.phase_id, str) or not action.phase_id.strip()
        ):
            return _reject("phase_id_required", "真人行动必须携带当前阶段编号")
        if action.phase_id and expected_phase_id and action.phase_id != expected_phase_id:
            return _reject("stale_phase", "该行动属于已经推进的旧阶段")

        event = getattr(engine, "human_response_event", None)
        if action.source != ActionSource.TIMEOUT and (
            getattr(engine, "human_response", None) is not None
            or (event is not None and callable(getattr(event, "is_set", None)) and event.is_set())
        ):
            return _reject("duplicate_action", "当前阶段已经提交过行动")
        options = getattr(engine, "human_action_options", {}) or {}
    elif action.source in {ActionSource.AI, ActionSource.SYSTEM, ActionSource.TIMEOUT}:
        if player is None:
            return _reject("actor_not_found", "自动行动座位不存在")
        context = _automatic_action_options(engine, action, player)
        if not context:
            return context
        options = context.payload
    else:
        return _reject("unsupported_action_source", "该行动来源尚未接入统一校验")

    return _validate_payload(action.action_type, dict(action.payload), options, action.source)


def submit_validated_action(engine: Any, action: GameAction) -> ActionValidationResult:
    result = validate_action(engine, action)
    if not result:
        return result
    engine.human_response = dict(result.payload)
    engine.human_response_event.set()
    return result


def validate_action_with_audit(engine: Any, action: GameAction) -> ActionValidationResult:
    """校验自动行动；拒绝时仅记录非公开元数据，不记录 payload。"""
    result = validate_action(engine, action)
    if not result and callable(getattr(engine, "add_log", None)):
        message = f"{action.source.value} 行动被统一校验拒绝：{result.code}"
        meta = {
            "actor_seat": action.actor_seat,
            "action_type": action.action_type,
            "source": action.source.value,
            "phase_id": action.phase_id,
            "code": result.code,
        }
        try:
            engine.add_log(
                "action_rejected",
                message,
                seat=action.actor_seat,
                audience=LogAudienceType.GOD,
                meta=meta,
            )
        except TypeError:
            # 兼容不认识 audience 的旧 add_log 签名；此时必须保留 legacy 私密位，
            # 不能为了兼容而让拒绝审计默认公开。
            engine.add_log("action_rejected", message, seat=action.actor_seat, is_public=False, meta=meta)
    return result


def validate_automatic_payload(
    engine: Any,
    actor_seat: int,
    action_type: str,
    payload: Dict[str, Any],
    *,
    source: ActionSource = ActionSource.AI,
) -> ActionValidationResult:
    """为 AI / timeout / system 调用方生成 phase id，并统一校验与审计。"""
    return validate_action_with_audit(
        engine,
        GameAction(
            actor_seat=int(actor_seat),
            action_type=str(action_type),
            payload=dict(payload),
            source=source,
            phase_id=begin_automatic_action(engine, actor_seat, action_type),
        ),
    )
