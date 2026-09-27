"""GameEngine 状态定义。"""

import asyncio
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional
from datetime import UTC, datetime

from app.services.admin_config import ensure_gateway_config, resolve_api_key, resolve_endpoint_base_url
from app.services.llm_client import Endpoint, LLMClient, get_process_llm_runtime
from app.services.llm_registry import ensure_llm_registry
from app.services.rules import ensure_rules_config
from app.domain.catalog import (
    Camp,
    DEFAULT_MODEL_POOL,
    PERSONALITIES,
    PERSONALITY_MAP,
    Personality,
    Role,
    WOLF_ROLES,
    normalize_model_ids,
)
from .controller import Controller


def _utc_now_iso() -> str:
    """UTC ISO8601 字符串，带 Z 后缀，便于前端用 new Date() 直接解析。"""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _int_key_dict(data: Dict[Any, Any]) -> Dict[int, Any]:
    return {int(k): v for k, v in (data or {}).items()}


class GamePhase(Enum):
    WAITING = "waiting"
    NIGHT = "night"
    DAY = "day"
    VOTE = "vote"
    ENDED = "ended"


@dataclass(init=False)
class Player:
    seat: int
    role: Role
    camp: Camp
    controller: Controller = Controller.AI
    initial_is_human: bool = False
    model_name: Optional[str] = None
    personality: Optional[Personality] = None
    avatar: str = "1f642.webp"
    alive: bool = True
    has_heal: bool = True  # Witch
    has_poison: bool = True  # Witch
    seer_results: Dict[int, str] = field(default_factory=dict)
    guard_last_target: Optional[int] = None
    fox_checks: Dict[int, str] = field(default_factory=dict)
    fox_power_active: bool = True
    angel_active: bool = True
    scapegoat_allow_voters: List[int] = field(default_factory=list)
    # 新角色属性
    lover: Optional[int] = None  # 情侣座位号
    idiot_revealed: bool = False  # 白痴是否已翻牌
    elder_lives: int = 2  # 长老生命数
    can_vote: bool = True  # 是否有投票权
    idol: Optional[int] = None  # 野孩子认定的榜样
    wild_child_awakened: bool = False  # 榜样死亡后是否转狼
    mason_peers: List[int] = field(default_factory=list)  # 共济会同伴
    cursed_turned: bool = False  # 被诅咒者是否已转狼
    blessing_used: bool = False  # 受祝福者是否已抵挡过一次袭击
    charm_target: Optional[int] = None  # 狼美人最近一次魅惑的玩家
    white_wolf_exploded: bool = False  # 白狼王是否已自爆

    def __init__(
        self,
        seat: int,
        role: Role,
        camp: Camp,
        is_human: Optional[bool] = None,
        model_name: Optional[str] = None,
        personality: Optional[Personality] = None,
        avatar: str = "1f642.webp",
        alive: bool = True,
        has_heal: bool = True,
        has_poison: bool = True,
        seer_results: Optional[Dict[int, str]] = None,
        guard_last_target: Optional[int] = None,
        fox_checks: Optional[Dict[int, str]] = None,
        fox_power_active: bool = True,
        angel_active: bool = True,
        scapegoat_allow_voters: Optional[List[int]] = None,
        lover: Optional[int] = None,
        idiot_revealed: bool = False,
        elder_lives: int = 2,
        can_vote: bool = True,
        idol: Optional[int] = None,
        wild_child_awakened: bool = False,
        mason_peers: Optional[List[int]] = None,
        cursed_turned: bool = False,
        blessing_used: bool = False,
        charm_target: Optional[int] = None,
        white_wolf_exploded: bool = False,
        controller: Optional[Controller] = None,
        initial_is_human: Optional[bool] = None,
    ) -> None:
        legacy_is_human = bool(is_human) if is_human is not None else False
        resolved_controller = Controller(controller) if controller is not None else (
            Controller.HUMAN_ORIGINAL if legacy_is_human else Controller.AI
        )
        if initial_is_human is None:
            resolved_initial = legacy_is_human or resolved_controller == Controller.HUMAN_ORIGINAL
        else:
            resolved_initial = bool(initial_is_human)

        self.seat = int(seat)
        self.role = Role(role)
        self.camp = Camp(camp)
        self.controller = resolved_controller
        self.initial_is_human = resolved_initial
        self.model_name = model_name
        self.personality = personality
        self.avatar = avatar
        self.alive = bool(alive)
        self.has_heal = bool(has_heal)
        self.has_poison = bool(has_poison)
        self.seer_results = dict(seer_results or {})
        self.guard_last_target = guard_last_target
        self.fox_checks = dict(fox_checks or {})
        self.fox_power_active = bool(fox_power_active)
        self.angel_active = bool(angel_active)
        self.scapegoat_allow_voters = list(scapegoat_allow_voters or [])
        self.lover = lover
        self.idiot_revealed = bool(idiot_revealed)
        self.elder_lives = int(elder_lives)
        self.can_vote = bool(can_vote)
        self.idol = idol
        self.wild_child_awakened = bool(wild_child_awakened)
        self.mason_peers = list(mason_peers or [])
        self.cursed_turned = bool(cursed_turned)
        self.blessing_used = bool(blessing_used)
        self.charm_target = charm_target
        self.white_wolf_exploded = bool(white_wolf_exploded)

    @property
    def is_human(self) -> bool:
        return self.controller in (Controller.HUMAN_ORIGINAL, Controller.HUMAN_TAKEOVER)

    def to_snapshot_dict(self) -> Dict[str, Any]:
        return {
            "seat": self.seat,
            "role": self.role.value,
            "camp": self.camp.value,
            "is_human": self.initial_is_human,
            "controller": self.controller.value,
            "initial_is_human": self.initial_is_human,
            "model_name": self.model_name,
            "personality": self.personality.code if self.personality else None,
            "avatar": self.avatar,
            "alive": self.alive,
            "has_heal": self.has_heal,
            "has_poison": self.has_poison,
            "seer_results": dict(self.seer_results),
            "guard_last_target": self.guard_last_target,
            "fox_checks": dict(self.fox_checks),
            "fox_power_active": self.fox_power_active,
            "angel_active": self.angel_active,
            "scapegoat_allow_voters": list(self.scapegoat_allow_voters),
            "lover": self.lover,
            "idiot_revealed": self.idiot_revealed,
            "elder_lives": self.elder_lives,
            "can_vote": self.can_vote,
            "idol": self.idol,
            "wild_child_awakened": self.wild_child_awakened,
            "mason_peers": list(self.mason_peers),
            "cursed_turned": self.cursed_turned,
            "blessing_used": self.blessing_used,
            "charm_target": self.charm_target,
            "white_wolf_exploded": self.white_wolf_exploded,
        }

    @classmethod
    def from_snapshot_dict(cls, data: Dict[str, Any], personality_map: Dict[str, Personality]) -> "Player":
        initial_is_human = bool(data.get("initial_is_human", data.get("is_human", False)))
        raw_controller = data.get("controller")
        controller = (
            Controller(raw_controller)
            if raw_controller
            else Controller.HUMAN_ORIGINAL if initial_is_human else Controller.AI
        )
        return cls(
            seat=int(data["seat"]),
            role=Role(data["role"]),
            camp=Camp(data["camp"]),
            controller=controller,
            initial_is_human=initial_is_human,
            model_name=data.get("model_name"),
            personality=personality_map.get(data.get("personality")),
            avatar=data.get("avatar", "1f642.webp"),
            alive=bool(data.get("alive", True)),
            has_heal=bool(data.get("has_heal", True)),
            has_poison=bool(data.get("has_poison", True)),
            seer_results=_int_key_dict(data.get("seer_results") or {}),
            guard_last_target=data.get("guard_last_target"),
            fox_checks=_int_key_dict(data.get("fox_checks") or {}),
            fox_power_active=bool(data.get("fox_power_active", True)),
            angel_active=bool(data.get("angel_active", True)),
            scapegoat_allow_voters=list(data.get("scapegoat_allow_voters") or []),
            lover=data.get("lover"),
            idiot_revealed=bool(data.get("idiot_revealed", False)),
            elder_lives=int(data.get("elder_lives", 2)),
            can_vote=bool(data.get("can_vote", True)),
            idol=data.get("idol"),
            wild_child_awakened=bool(data.get("wild_child_awakened", False)),
            mason_peers=list(data.get("mason_peers") or []),
            cursed_turned=bool(data.get("cursed_turned", False)),
            blessing_used=bool(data.get("blessing_used", False)),
            charm_target=data.get("charm_target"),
            white_wolf_exploded=bool(data.get("white_wolf_exploded", False)),
        )

    def to_public_dict(self) -> Dict[str, Any]:
        """Public info visible to all"""
        data = {
            "seat": self.seat,
            "is_human": self.initial_is_human,
            "avatar": self.avatar,
            "alive": self.alive,
            "model_name": self.model_name if not self.initial_is_human else None,
            "personality_name": self.personality.name if self.personality else None,
        }
        if self.idiot_revealed:
            data["revealed_role"] = self.role.value
            data["can_vote"] = self.can_vote
        return data

    def to_private_dict(self, players: Optional[Dict[int, "Player"]] = None) -> Dict[str, Any]:
        """Private info for this player only"""
        data = self.to_public_dict()
        data["is_human"] = self.is_human
        data["controller"] = self.controller.value
        data["role"] = self.role.value
        data["camp"] = self.camp.value
        if self.camp == Camp.WOLF:
            data["wolf_peers"] = sorted(
                player.seat
                for player in (players or {}).values()
                if player.seat != self.seat and player.alive and player.camp == Camp.WOLF
            )
        if self.role == Role.WITCH:
            data["has_heal"] = self.has_heal
            data["has_poison"] = self.has_poison
            data["witch_antidote"] = int(self.has_heal)
            data["witch_poison"] = int(self.has_poison)
        if self.role == Role.SEER:
            data["seer_results"] = self.seer_results
        if self.role == Role.FOX:
            data["fox_checks"] = self.fox_checks
            data["fox_power_active"] = self.fox_power_active
            data["fox_disabled"] = not self.fox_power_active
        if self.role == Role.GUARD:
            data["guard_last_target"] = self.guard_last_target
            data["last_guard_target"] = self.guard_last_target
        if self.role == Role.ANGEL:
            data["angel_active"] = self.angel_active
        if self.role == Role.SCAPEGOAT:
            data["scapegoat_allow_voters"] = list(self.scapegoat_allow_voters)
        if self.lover:
            data["lover"] = self.lover
        if self.role == Role.ELDER:
            data["elder_lives"] = self.elder_lives
        if self.role == Role.IDIOT:
            data["can_vote"] = self.can_vote
            data["idiot_revealed"] = self.idiot_revealed
            data["idiot_flipped"] = self.idiot_revealed
        if self.role == Role.WILD_CHILD:
            data["idol"] = self.idol
            data["wild_child_model"] = self.idol
            data["wild_child_awakened"] = self.wild_child_awakened
        if self.role == Role.MASON:
            data["mason_peers"] = list(self.mason_peers)
        if self.role == Role.CURSED:
            data["cursed_turned"] = self.cursed_turned
        if self.role == Role.BLESSED:
            data["blessing_used"] = self.blessing_used
            data["blessed_shield_active"] = not self.blessing_used
        if self.role == Role.BEAUTY:
            data["charm_target"] = self.charm_target
        if self.role == Role.WHITE_WOLF:
            data["white_wolf_exploded"] = self.white_wolf_exploded
        return data


class GameEngineBase:
    def __init__(self, game_id: str, config: Dict[str, Any], god_mode_password: Optional[str] = None):
        self.game_id = game_id
        self.config = config
        ensure_rules_config(self.config)
        self.players: Dict[int, Player] = {}
        self.total_players = 0
        self.num_wolves = 0
        self.phase = GamePhase.WAITING
        self.day_count = 0
        self.night_count = 0
        self.paused = False
        self.task_failed = False
        self.winner: Optional[str] = None
        self.end_reason: Optional[str] = None
        self.logs: List[Dict[str, Any]] = []
        self.takeover_log: List[Dict[str, Any]] = []
        self.observer_dead_seats: set[int] = set()
        self.takeover_lock = asyncio.Lock()
        self.log_sequence = 0
        self.start_time: Optional[datetime] = None
        self.angel_victory_seat: Optional[int] = None
        self.restricted_voters_next_day: Optional[set[int]] = None
        self.current_votes: Dict[int, int] = {}
        self.vote_counts: Dict[int, int] = {}
        
        # 上帝模式
        self.god_mode_password: Optional[str] = god_mode_password
        # 真人座位私密视角凭据；由 GameManager 创建对局时签发。
        self.seat_secrets: Dict[int, str] = {}
        
        # 当前行动角色提示（用于前端展示"XXX请睁眼"）
        self.current_action_role: Optional[str] = None
        self.current_action_message: Optional[str] = None
        
        # 冥界复盘数据 - 死亡角色的虚拟行动记录（与真实对局完全隔离）
        self.phantom_actions: List[Dict[str, Any]] = []
        self.powers_disabled = False
        self.cupid_paired = False
        
        # Human action waiting
        self.waiting_for_human: Optional[int] = None
        self.human_action_type: Optional[str] = None
        self.human_action_options: Dict[str, Any] = {}
        self.human_action_phase_id: Optional[str] = None
        self.human_action_sequence: int = 0
        self.automatic_action_sequence: int = 0
        self.current_vote_candidates: Optional[List[int]] = None
        self.human_response: Optional[Any] = None
        self.human_response_event = asyncio.Event()
        
        # Night results
        self.night_kill_target: Optional[int] = None
        self.night_healed: bool = False
        self.night_poisoned: Optional[int] = None
        self.night_guarded: Optional[int] = None

        # 白天因白狼王自爆而中断时设为 True，跳过剩余发言和投票
        self.day_aborted: bool = False
        self.day_summary: Dict[str, Any] = {}
        
        # WebSocket broadcast callback
        self.broadcast: Optional[Callable] = None
        self.snapshot_repo = None
        
        # LLM config
        api_config = ensure_gateway_config(config)
        llm_registry = ensure_llm_registry(config)
        primary = api_config.get("primary", {})
        self.api_base_url = str(primary.get("base_url") or api_config.get("base_url", "https://api.killerbest.com")).rstrip("/")
        self.api_v1_base_url = self.api_base_url if self.api_base_url.endswith("/v1") else f"{self.api_base_url}/v1"
        self.api_key = resolve_api_key(api_config, primary)
        timeout_upper = int(self.config.get("rules", {}).get("defaults", {}).get("ai_action_timeout_upper", 90) or 90)
        self.default_timeout = min(float(api_config.get("default_timeout", 60)), timeout_upper)
        self.model_timeout_map = api_config.get("model_timeout_map", {})
        self.model_timeout_map = {
            model: min(float(timeout), timeout_upper)
            for model, timeout in self.model_timeout_map.items()
        } if isinstance(self.model_timeout_map, dict) else {}
        self.models_pool = normalize_model_ids(config.get("models", DEFAULT_MODEL_POOL))
        retry_policy = api_config.get("retry_policy", {})
        circuit_breaker = api_config.get("circuit_breaker", {})
        llm_runtime = get_process_llm_runtime(
            max_concurrent_requests=api_config.get("max_concurrent_requests", 4),
            circuit_failure_threshold=circuit_breaker.get("failure_threshold", 2),
            circuit_cooldown_seconds=circuit_breaker.get("cooldown_seconds", 30.0),
            half_open_max_probes=circuit_breaker.get("half_open_max_probes", 1),
            endpoint_failure_model_threshold=circuit_breaker.get("endpoint_failure_model_threshold", 2),
            endpoint_failure_window_seconds=circuit_breaker.get("endpoint_failure_window_seconds", 15.0),
        )
        endpoints = []
        primary_base_url = resolve_endpoint_base_url(primary)
        if (
            primary.get("active", True)
            and primary_base_url
            and self.api_key
        ):
            endpoints.append(Endpoint(
                id="primary",
                label=str(primary.get("label") or "Primary"),
                base_url=primary_base_url,
                api_key=self.api_key,
                priority=int(primary.get("priority", 0) or 0),
                active=bool(primary.get("active", True)),
                supported_models=frozenset(
                    llm_registry.get("endpoint_models", {}).get("primary", [])
                ),
                model_priority_overrides={
                    model_id: int(overrides["primary"])
                    for model_id, overrides in llm_registry.get("priority_overrides", {}).items()
                    if isinstance(overrides, dict) and "primary" in overrides
                },
            ))
        for item in api_config.get("fallbacks", []):
            if not item.get("active", True):
                continue
            fallback_base_url = resolve_endpoint_base_url(item)
            fallback_api_key = resolve_api_key(api_config, item)
            if not fallback_base_url or not fallback_api_key:
                continue
            endpoints.append(
                Endpoint(
                    id=str(item.get("id", "")),
                    label=str(item.get("label") or item.get("id") or "Fallback"),
                    base_url=fallback_base_url,
                    api_key=fallback_api_key,
                    priority=int(item.get("priority", 0) or 0),
                    active=bool(item.get("active", True)),
                    supported_models=frozenset(
                        llm_registry.get("endpoint_models", {}).get(str(item.get("id", "")), [])
                    ),
                    model_priority_overrides={
                        model_id: int(overrides[str(item.get("id", ""))])
                        for model_id, overrides in llm_registry.get("priority_overrides", {}).items()
                        if isinstance(overrides, dict) and str(item.get("id", "")) in overrides
                    },
                )
            )

        # 真正负责 LLM 调用 + 重试的客户端，engine 只负责拼消息和写日志
        self.llm_client: LLMClient = LLMClient(
            endpoints=endpoints,
            default_timeout=self.default_timeout,
            model_timeout_map=self.model_timeout_map,
            max_attempts_per_endpoint=retry_policy.get("max_attempts_per_endpoint", 3),
            attempt_budgets={
                "realtime": retry_policy.get("realtime_max_attempts_per_endpoint", 3),
                "background": retry_policy.get("background_max_attempts_per_endpoint", 1),
            },
            backoff_schedule=retry_policy.get("backoff_seconds", (0.6, 1.8)),
            jitter_ratio=retry_policy.get("jitter_ratio", 0.2),
            retryable_http=retry_policy.get("retryable_http"),
            add_log=self.add_log,
            runtime=llm_runtime,
            should_abort=lambda: self.paused or self.phase == GamePhase.ENDED,
        )
