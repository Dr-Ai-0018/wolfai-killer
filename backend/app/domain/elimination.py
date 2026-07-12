"""
玩家淘汰链流程辅助。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.domain.catalog import Camp, Role
from app.domain.resolution import (
    WOLF_KING_SHOOT_CAUSES,
    find_beauty_charm_chain_target,
    find_lover_chain_target,
    resolve_immediate_elimination_rule,
)
from app.services.rules import get_rule_from_config


async def resolve_immediate_elimination(engine: Any, seat: int, cause: str) -> Optional[List[int]]:
    player = engine.players[seat]
    engine_config = getattr(engine, "config", {})
    immediate_effect = resolve_immediate_elimination_rule(player, cause, engine.day_count, engine_config)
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
            meta={"seat": seat, "role": player.role.value, "cause": cause, "elder_lives": player.elder_lives},
        )
        await engine.emit_private_role_update(seat)
        return []

    if immediate_effect.kind == "blessed_survive":
        engine.add_log(
            "system",
            f"{seat}号受祝福者抵挡了第一次狼人袭击，侥幸存活。",
            meta={"seat": seat, "role": player.role.value, "cause": cause, "blessing_used": True},
        )
        await engine.emit_private_role_update(seat)
        return []

    if immediate_effect.kind == "cursed_turn":
        engine.add_log(
            "system",
            f"{seat}号被狼人诅咒后未死亡，已秘密转入狼人阵营。",
            seat=seat,
            is_public=False,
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


def apply_primary_elimination(engine: Any, seat: int, cause: str) -> List[int]:
    player = engine.players[seat]
    player.alive = False
    eliminated = [seat]

    if player.role == Role.ELDER and engine.should_disable_powers_for_elder(cause):
        engine.disable_good_powers()

    lover_seat = find_lover_chain_target(engine.players, seat)
    if lover_seat:
        lover = engine.players[lover_seat]
        lover.alive = False
        eliminated.append(lover_seat)
        engine.add_log(
            "system",
            f"{lover_seat}号因情侣殉情而死亡。",
            meta={"seat": lover_seat, "cause": "lover_suicide", "lover_of": seat},
        )
        if lover.role == Role.ELDER and engine.should_disable_powers_for_elder("lover_suicide"):
            engine.disable_good_powers()

    charm_seat = find_beauty_charm_chain_target(engine.players, seat, cause, getattr(engine, "config", {}))
    if charm_seat and charm_seat not in eliminated:
        charm = engine.players[charm_seat]
        charm.alive = False
        eliminated.append(charm_seat)
        engine.add_log(
            "beauty_charm_chain",
            f"{charm_seat}号被狼美人魅惑，随{seat}号陪葬而死，无技能、无遗言。",
            meta={"seat": charm_seat, "cause": "beauty_charm_chain", "beauty": seat},
        )

    return eliminated


async def resolve_post_elimination_effects(engine: Any, eliminated: List[int]) -> None:
    awakened_children: List[int] = []
    for eliminated_seat in list(eliminated):
        awakened_children.extend(await engine.awaken_wild_children_for_idol(eliminated_seat))
    if awakened_children:
        engine.add_log(
            "system",
            "有野孩子在榜样死亡后秘密转化为狼人。",
            is_public=False,
            meta={"awakened": awakened_children, "eliminated": list(eliminated)},
        )


async def resolve_super_saint_revenge(
    engine: Any,
    player: Any,
    seat: int,
    cause: str,
    allow_hunter: bool,
    context: Dict[str, Any],
    eliminated: List[int],
) -> None:
    if cause != "vote" or player.role != Role.SUPER_SAINT:
        return

    last_voter = context.get("last_voter")
    if not isinstance(last_voter, int):
        return

    target = engine.players.get(last_voter)
    if not target or not target.alive:
        return

    eliminated.extend(
        await engine.eliminate_player(
            last_voter,
            "super_saint",
            allow_hunter=allow_hunter,
            context={"triggered_by": seat},
        )
    )
    engine.add_log(
        "super_saint",
        f"{seat}号圣徒被公投出局后发动反噬，带走了最后投票的{last_voter}号。",
        seat=seat,
        meta={"seat": seat, "target": last_voter, "cause": "vote"},
    )


# 猎人在以下死因下无法开枪：女巫毒杀（标准规则）、被狼美人魅惑陪葬（无技能无遗言）。
HUNTER_SHOOT_BLOCKED_CAUSES = {"poison"}


async def resolve_hunter_chain(
    engine: Any,
    eliminated: List[int],
    allow_hunter: bool,
    cause: str = "",
) -> None:
    if not allow_hunter:
        return
    if cause in HUNTER_SHOOT_BLOCKED_CAUSES:
        return

    primary_seat = eliminated[0] if eliminated else None
    for eliminated_seat in list(eliminated):
        eliminated_player = engine.players[eliminated_seat]
        if eliminated_player.role != Role.HUNTER:
            continue
        if engine.powers_disabled:
            continue
        # 被狼美人陪葬带走的玩家无技能、无遗言，不触发猎人开枪。
        if eliminated_seat != primary_seat:
            charm_log = next(
                (
                    log for log in reversed(engine.logs)
                    if log.get("type") == "beauty_charm_chain"
                    and (log.get("meta") or {}).get("seat") == eliminated_seat
                ),
                None,
            )
            if charm_log:
                continue
        await engine.hunter_action(eliminated_seat)


async def resolve_wolf_king_chain(
    engine: Any,
    primary_seat: int,
    cause: str,
    eliminated: List[int],
    allow_wolf_king: bool,
) -> None:
    """狼王在被票/被刀/被枪带走时开枪。仅对本次直接出局者触发，殉情/陪葬等链式死亡不触发。"""
    if not allow_wolf_king:
        return
    causes = set(get_rule_from_config(getattr(engine, "config", {}), "wolf_king_shoot_causes", WOLF_KING_SHOOT_CAUSES))
    if cause not in causes:
        return
    if primary_seat not in eliminated:
        return

    player = engine.players.get(primary_seat)
    if not player or player.role != Role.WOLF_KING:
        return

    # 作为最后一只狼出局时不再开枪。
    if not engine.get_alive_wolves():
        engine.add_log(
            "wolf_king",
            f"{primary_seat}号狼王作为场上最后一只狼出局，不再开枪。",
            seat=primary_seat,
            meta={"seat": primary_seat, "cause": cause, "action": "skip_last_wolf"},
        )
        return

    await engine.wolf_king_action(primary_seat, cause)
