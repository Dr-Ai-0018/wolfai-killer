"""
首夜特殊角色行动流程辅助。
"""

from __future__ import annotations

import random
from typing import Any, List, Optional

from app.domain.catalog import Role
from app.domain.special_roles import (
    apply_cupid_pair,
    apply_wild_child_idol,
    build_cupid_action_log,
    build_cupid_phantom_decision,
    build_lover_info_payload,
    build_wild_child_action_log,
    build_wild_child_info_payload,
    build_wild_child_phantom_decision,
    parse_cupid_pair_response,
    parse_wild_child_target_response,
)
from app.domain.action_pipeline import validate_automatic_payload
from app.domain.cancellation import resumable_sleep, wait_if_paused_or_ended
from app.domain.lovers import (
    build_lover_link_content,
    build_lover_private_payload,
    lovers_know_each_other_seat,
)
from app.domain.log_audience import private_audience_with_god


async def run_cupid_action(engine: Any) -> None:
    await wait_if_paused_or_ended(engine)
    cupid = engine.get_player_by_role_any(Role.CUPID)
    if not cupid:
        await resumable_sleep(engine, random.uniform(2.0, 4.0))
        return

    candidates = engine.get_alive_seats()
    requested_pair: Optional[List[int]] = None

    if cupid.alive:
        if cupid.is_human:
            response = await engine.wait_for_human(
                cupid.seat,
                "cupid",
                {
                    "candidates": candidates,
                    "message": "请选择两名玩家成为情侣",
                },
            )
            requested_pair = parse_cupid_pair_response(response, candidates)
        else:
            generated_pair = await engine.generate_ai_cupid_pair(cupid, candidates)
            if not generated_pair:
                return
            validation = validate_automatic_payload(engine, cupid.seat, "cupid", {"pair": generated_pair})
            if not validation:
                return
            requested_pair = validation.payload.get("pair")
    else:
        if not cupid.initial_is_human:
            pair = await engine.generate_ai_cupid_pair(cupid, candidates)
            engine.add_phantom_action("丘比特", cupid.seat, "cupid", None, build_cupid_phantom_decision(pair), engine.night_count)
        else:
            await resumable_sleep(engine, random.uniform(5.0, 30.0))
        return

    await wait_if_paused_or_ended(engine)
    # 真人超时/非法提交不再随机替其做不可逆配对；AI 结果已通过统一校验。
    if not requested_pair:
        return
    pair = list(requested_pair)
    if apply_cupid_pair(engine.players, pair):
        engine.cupid_paired = True
        payload = build_cupid_action_log(cupid.seat, pair)
        engine.add_log(
            payload["type"], payload["content"], seat=payload["seat"],
            audience=private_audience_with_god("seat", [cupid.seat]), meta=payload["meta"],
        )
        config = getattr(engine, "config", {})
        link_content = build_lover_link_content(
            engine.players[pair[0]],
            engine.players[pair[1]],
            config,
        )
        if lovers_know_each_other_seat(config):
            engine.add_log(
                "lover_link",
                link_content,
                audience=private_audience_with_god("lovers", pair),
                meta={"pair": sorted(pair), "action": "link"},
            )
        else:
            for linked_seat in pair:
                engine.add_log(
                    "lover_link",
                    link_content,
                    seat=linked_seat,
                    audience=private_audience_with_god("seat", [linked_seat]),
                    meta={"action": "link", "identity_hidden": True},
                )
        for seat in pair:
            private_payload = build_lover_private_payload(
                engine.players[seat],
                engine.players,
                config,
            )
            await engine.emit(
                "lover_info",
                build_lover_info_payload(
                    private_payload.get("lover"),
                    lover_hidden=bool(private_payload.get("lover_hidden")),
                    lover_role=private_payload.get("lover_role"),
                ),
                to_seat=seat,
            )
            await engine.emit_private_role_update(seat)


async def run_wild_child_action(engine: Any) -> None:
    await wait_if_paused_or_ended(engine)
    wild_child = engine.get_player_by_role_any(Role.WILD_CHILD)
    if not wild_child or wild_child.idol is not None:
        await resumable_sleep(engine, random.uniform(2.0, 4.0))
        return

    candidates = [seat for seat in engine.get_alive_seats() if seat != wild_child.seat]
    requested_idol: Optional[int] = None

    if wild_child.alive:
        if wild_child.is_human:
            response = await engine.wait_for_human(
                wild_child.seat,
                "wild_child",
                {
                    "candidates": candidates,
                    "message": "请选择一名玩家作为你的榜样；若他死亡，你将转入狼人阵营",
                },
            )
            requested_idol = parse_wild_child_target_response(response, candidates)
        else:
            generated_idol = await engine.generate_ai_wild_child_idol(wild_child, candidates)
            if generated_idol is None:
                return
            validation = validate_automatic_payload(
                engine,
                wild_child.seat,
                "wild_child",
                {"target": generated_idol},
            )
            if not validation:
                return
            requested_idol = validation.payload.get("target")
    else:
        if not wild_child.initial_is_human:
            idol = await engine.generate_ai_wild_child_idol(wild_child, candidates)
            engine.add_phantom_action(
                "野孩子",
                wild_child.seat,
                "wild_child",
                idol,
                build_wild_child_phantom_decision(idol),
                engine.night_count,
            )
        else:
            await resumable_sleep(engine, random.uniform(5.0, 30.0))
        return

    await wait_if_paused_or_ended(engine)
    # 真人超时/非法提交不再随机替其选择不可逆榜样；AI 结果已通过统一校验。
    if requested_idol is None:
        return
    idol = requested_idol
    if apply_wild_child_idol(wild_child, idol):
        payload = build_wild_child_action_log(wild_child.seat, idol)
        engine.add_log(
            payload["type"], payload["content"], seat=payload["seat"],
            audience=private_audience_with_god("seat", [wild_child.seat]), meta=payload["meta"],
        )
        await engine.emit("wild_child_info", build_wild_child_info_payload(idol), to_seat=wild_child.seat)
        await engine.emit_private_role_update(wild_child.seat)
