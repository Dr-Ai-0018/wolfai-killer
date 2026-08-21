"""统一死亡事件与结算队列。"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
from typing import Any, Deque, Dict, Iterable, List, Optional, Union

from app.domain.catalog import Camp, Role
from app.domain.resolution import (
    WOLF_KING_SHOOT_CAUSES,
    find_beauty_charm_chain_target,
    find_lover_chain_target,
    resolve_immediate_elimination_rule,
)
from app.domain.log_audience import private_audience_with_god
from app.services.rules import get_rule_from_config


# 猎人在以下死因下无法开枪；狼美人陪葬由事件本身关闭死亡技能。
HUNTER_SHOOT_BLOCKED_CAUSES = {"poison"}


@dataclass(frozen=True)
class SettlementEvent:
    """一条待结算的死亡事件；凭据和客户端原始 payload 不得进入 context。"""

    target: int
    reason: str
    source_seat: Optional[int] = None
    source_role: Optional[str] = None
    trigger_death_skill: bool = True
    allow_hunter: bool = True
    allow_wolf_king: bool = True
    context: Dict[str, Any] = field(default_factory=dict)
    event_type: str = "death"

    def to_meta(self) -> Dict[str, Any]:
        meta: Dict[str, Any] = {
            "event_type": self.event_type,
            "target": self.target,
            "reason": self.reason,
            "source_seat": self.source_seat,
            "source_role": self.source_role,
            "trigger_death_skill": self.trigger_death_skill,
            "allow_hunter": self.allow_hunter,
            "allow_wolf_king": self.allow_wolf_king,
        }
        if self.context:
            meta["context"] = dict(self.context)
        return meta


@dataclass(frozen=True)
class _DeathSkillTrigger:
    event: SettlementEvent


SettlementQueueItem = Union[SettlementEvent, _DeathSkillTrigger]


def build_settlement_event(
    engine: Any,
    seat: int,
    cause: str,
    *,
    allow_hunter: bool = True,
    allow_wolf_king: bool = True,
    context: Optional[Dict[str, Any]] = None,
) -> SettlementEvent:
    """把旧 eliminate_player 参数规范化为显式死亡事件。"""

    event_context = dict(context or {})
    source_seat = next(
        (
            value
            for value in (
                event_context.get("shooter"),
                event_context.get("triggered_by"),
                event_context.get("source_seat"),
            )
            if isinstance(value, int)
        ),
        None,
    )
    source_role: Optional[str] = None
    if source_seat is not None:
        source = getattr(engine, "players", {}).get(source_seat)
        if source is not None:
            source_role = source.role.value
    if source_role is None and cause == "wolf_kill":
        source_role = Role.WOLF.value
    if source_role is None and cause == "poison":
        source_role = Role.WITCH.value

    return SettlementEvent(
        target=seat,
        reason=cause,
        source_seat=source_seat,
        source_role=source_role,
        trigger_death_skill=True,
        allow_hunter=allow_hunter,
        allow_wolf_king=allow_wolf_king,
        context=event_context,
    )


async def resolve_immediate_elimination(engine: Any, seat: int, cause: str) -> Optional[List[int]]:
    """处理免死、转化和天使即时胜利等淘汰前规则。"""

    player = engine.players[seat]
    engine_config = getattr(engine, "config", {})
    immediate_effect = resolve_immediate_elimination_rule(
        player,
        cause,
        engine.day_count,
        engine_config,
        night_count=engine.night_count,
    )
    if not immediate_effect:
        return None

    if immediate_effect.kind == "angel_victory":
        engine.angel_victory_seat = seat
        engine.add_log(
            "angel_victory",
            f"{seat}号天使在开局阶段达成了自己的死亡胜利条件。",
            seat=seat,
            meta={"seat": seat, "role": player.role.value, "cause": cause, "winner": "天使阵营"},
        )
        return [seat]

    if immediate_effect.kind == "elder_survive":
        engine.add_log(
            "system",
            f"{seat}号长老承受了第一次狼人袭击，侥幸存活。",
            seat=seat,
            audience=private_audience_with_god("seat", [seat]),
            meta={"seat": seat, "role": player.role.value, "cause": cause, "elder_lives": player.elder_lives},
        )
        await engine.emit_private_role_update(seat)
        return []

    if immediate_effect.kind == "blessed_survive":
        engine.add_log(
            "system",
            f"{seat}号受祝福者抵挡了第一次狼人袭击，侥幸存活。",
            seat=seat,
            audience=private_audience_with_god("seat", [seat]),
            meta={"seat": seat, "role": player.role.value, "cause": cause, "blessing_used": True},
        )
        await engine.emit_private_role_update(seat)
        return []

    if immediate_effect.kind == "cursed_turn":
        engine.add_log(
            "system",
            f"{seat}号被狼人诅咒后未死亡，已秘密转入狼人阵营。",
            seat=seat,
            audience=private_audience_with_god("seat", [seat]),
            meta={"seat": seat, "role": player.role.value, "cause": cause, "action": "turn_wolf"},
        )
        await engine.emit("cursed_turned", {"camp": Camp.WOLF.value}, to_seat=seat)
        await engine.emit_private_role_update(seat)
        return []

    if immediate_effect.kind == "idiot_reveal":
        engine.add_log(
            "reveal",
            f"{seat}号被票出时翻牌为白痴，免于出局，但此后失去投票权。",
            meta={"seat": seat, "role": player.role.value, "cause": cause, "can_vote": False},
        )
        await engine.emit_private_role_update(seat)
        return []

    return None


class SettlementQueue:
    """单局串行死亡结算队列；连锁死亡和死亡技能均追加到同一队列。"""

    def __init__(self, engine: Any) -> None:
        self.engine = engine
        self.pending: Deque[SettlementQueueItem] = deque()
        self.eliminated: List[int] = []
        self.events: List[SettlementEvent] = []
        self.awakened_children: List[int] = []

    def enqueue_initial(self, events: Iterable[SettlementEvent]) -> None:
        self.pending.extend(events)

    def enqueue_followups(self, events: Iterable[SettlementEvent]) -> None:
        """把技能产生的新死亡放到当前结算之前，保持旧链式语义。"""

        items = list(events)
        for event in reversed(items):
            self.pending.appendleft(event)

    async def run(self) -> List[int]:
        while self.pending:
            item = self.pending.popleft()
            if isinstance(item, _DeathSkillTrigger):
                await self._resolve_death_skill(item.event)
                continue

            skill_events = await self._settle_death_tree(item)
            for event in reversed(skill_events):
                self.pending.appendleft(_DeathSkillTrigger(event))

        if self.awakened_children:
            self.engine.add_log(
                "system",
                "有野孩子在榜样死亡后秘密转化为狼人。",
                audience="god",
                meta={
                    "awakened": list(dict.fromkeys(self.awakened_children)),
                    "eliminated": list(self.eliminated),
                },
            )
        return list(self.eliminated)

    def _record_death(self, event: SettlementEvent) -> None:
        self.events.append(event)
        if event.target not in self.eliminated:
            self.eliminated.append(event.target)
        self.engine.add_log(
            "settlement",
            f"结算死亡事件：{event.target}号，原因={event.reason}",
            seat=event.target,
            audience="god",
            meta=event.to_meta(),
        )

        if event.reason == "lover_suicide":
            self.engine.add_log(
                "system",
                f"{event.target}号因情侣殉情而死亡。",
                meta={
                    "seat": event.target,
                    "cause": event.reason,
                    "lover_of": event.context.get("lover_of"),
                },
            )
        elif event.reason == "beauty_charm_chain":
            self.engine.add_log(
                "beauty_charm_chain",
                f"{event.target}号被狼美人魅惑，随{event.source_seat}号陪葬而死，无技能、无遗言。",
                meta={"seat": event.target, "cause": event.reason, "beauty": event.source_seat},
            )

    async def _settle_death_tree(self, event: SettlementEvent) -> List[SettlementEvent]:
        player = self.engine.players.get(event.target)
        if player is None or not player.alive:
            return []

        immediate_result = await resolve_immediate_elimination(self.engine, event.target, event.reason)
        if immediate_result is not None:
            if not player.alive:
                self._record_death(
                    replace(
                        event,
                        trigger_death_skill=False,
                        allow_hunter=False,
                        allow_wolf_king=False,
                    )
                )
            return []

        player.alive = False
        self._record_death(event)

        if player.role == Role.ELDER and self.engine.should_disable_powers_for_elder(event.reason):
            self.engine.disable_good_powers()

        awakened = await self.engine.awaken_wild_children_for_idol(event.target)
        self.awakened_children.extend(awakened)

        skill_events: List[SettlementEvent] = [event]
        child_events: List[SettlementEvent] = []
        lover_seat = find_lover_chain_target(self.engine.players, event.target)
        if lover_seat:
            child_events.append(
                SettlementEvent(
                    target=lover_seat,
                    reason="lover_suicide",
                    source_seat=event.target,
                    source_role=player.role.value,
                    trigger_death_skill=event.trigger_death_skill,
                    allow_hunter=(
                        event.allow_hunter and event.reason not in HUNTER_SHOOT_BLOCKED_CAUSES
                    ),
                    allow_wolf_king=False,
                    context={"lover_of": event.target, "root_reason": event.reason},
                )
            )

        charm_seat = find_beauty_charm_chain_target(
            self.engine.players,
            event.target,
            event.reason,
            getattr(self.engine, "config", {}),
        )
        if charm_seat and charm_seat != lover_seat:
            child_events.append(
                SettlementEvent(
                    target=charm_seat,
                    reason="beauty_charm_chain",
                    source_seat=event.target,
                    source_role=player.role.value,
                    trigger_death_skill=False,
                    allow_hunter=False,
                    allow_wolf_king=False,
                    context={"beauty": event.target, "root_reason": event.reason},
                )
            )

        for child_event in child_events:
            skill_events.extend(await self._settle_death_tree(child_event))

        if event.reason == "vote" and player.role == Role.SUPER_SAINT:
            last_voter = event.context.get("last_voter")
            target = self.engine.players.get(last_voter) if isinstance(last_voter, int) else None
            if target is not None and target.alive:
                revenge_event = SettlementEvent(
                    target=last_voter,
                    reason="super_saint",
                    source_seat=event.target,
                    source_role=player.role.value,
                    trigger_death_skill=event.trigger_death_skill,
                    allow_hunter=event.allow_hunter,
                    allow_wolf_king=event.allow_wolf_king,
                    context={"triggered_by": event.target},
                )
                revenge_skill_events = await self._settle_death_tree(revenge_event)
                if last_voter in self.eliminated:
                    self.engine.add_log(
                        "super_saint",
                        f"{event.target}号圣徒被公投出局后发动反噬，带走了最后投票的{last_voter}号。",
                        seat=event.target,
                        meta={"seat": event.target, "target": last_voter, "cause": "vote"},
                    )
                # 旧语义中圣徒反噬完整结算后，才处理圣徒/情侣等开枪技能。
                skill_events = revenge_skill_events + skill_events

        return skill_events

    async def _resolve_death_skill(self, event: SettlementEvent) -> None:
        if not event.trigger_death_skill:
            return

        player = self.engine.players[event.target]
        if player.role == Role.HUNTER:
            if not event.allow_hunter:
                return
            if event.reason in HUNTER_SHOOT_BLOCKED_CAUSES:
                return
            if self.engine.powers_disabled:
                return
            await self.engine.hunter_action(event.target)
            return

        if player.role != Role.WOLF_KING or not event.allow_wolf_king:
            return
        causes = set(
            get_rule_from_config(
                getattr(self.engine, "config", {}),
                "wolf_king_shoot_causes",
                WOLF_KING_SHOOT_CAUSES,
            )
        )
        if event.reason not in causes:
            return
        if not self.engine.get_alive_wolves():
            self.engine.add_log(
                "wolf_king",
                f"{event.target}号狼王作为场上最后一只狼出局，不再开枪。",
                seat=event.target,
                meta={"seat": event.target, "cause": event.reason, "action": "skip_last_wolf"},
            )
            return
        await self.engine.wolf_king_action(event.target, event.reason)
