"""玩家行动与出局连锁 mixin。"""

from typing import Any, Dict, Optional

from app.domain.catalog import Role
from app.domain.action_pipeline import ActionSource, validate_automatic_payload
from app.domain.engine.controller import Controller
from app.domain.elimination import (
    apply_primary_elimination,
    resolve_hunter_chain,
    resolve_immediate_elimination,
    resolve_post_elimination_effects,
    resolve_super_saint_revenge,
    resolve_wolf_king_chain,
)
from app.domain.first_night import run_cupid_action, run_wild_child_action
from app.domain.night.roles import run_fox_action, run_guard_action, run_seer_action, run_witch_action, run_wolf_action


class _ActionsMixin:
    def _mark_eliminated_observers(self, eliminated: list[int]) -> None:
        for eliminated_seat in eliminated:
            eliminated_player = self.players.get(eliminated_seat)
            if not eliminated_player:
                continue
            if eliminated_player.controller not in (
                Controller.HUMAN_ORIGINAL,
                Controller.HUMAN_TAKEOVER,
            ):
                continue
            eliminated_player.controller = Controller.OBSERVER_DEAD
            self.observer_dead_seats.add(eliminated_seat)

    async def eliminate_player(
        self,
        seat: int,
        cause: str,
        allow_hunter: bool = True,
        allow_wolf_king: bool = True,
        context: Optional[Dict[str, Any]] = None,
    ) -> list[int]:
        player = self.players[seat]
        if not player.alive:
            return []
        context = context or {}

        immediate_result = await resolve_immediate_elimination(self, seat, cause)
        if immediate_result is not None:
            self._mark_eliminated_observers(
                [eliminated_seat for eliminated_seat in immediate_result if not self.players[eliminated_seat].alive]
            )
            await self._maybe_snapshot()
            return immediate_result

        eliminated = apply_primary_elimination(self, seat, cause)
        await resolve_post_elimination_effects(self, eliminated)
        await resolve_super_saint_revenge(self, player, seat, cause, allow_hunter, context, eliminated)
        await resolve_hunter_chain(self, eliminated, allow_hunter, cause)
        await resolve_wolf_king_chain(self, seat, cause, eliminated, allow_wolf_king)
        self._mark_eliminated_observers(eliminated)

        await self._maybe_snapshot()
        return eliminated

    async def scapegoat_choose_voters(self, scapegoat_seat: int) -> list[int]:
        scapegoat = self.players[scapegoat_seat]
        alive_others = [seat for seat in self.get_alive_seats() if seat != scapegoat_seat]
        allowed: list[int] = []

        if not alive_others:
            scapegoat.scapegoat_allow_voters = []
            self.restricted_voters_next_day = set()
            return []

        if scapegoat.is_human:
            response = await self.wait_for_human(scapegoat_seat, "scapegoat", {
                "candidates": alive_others,
                "message": "你是替罪羊，请选择下一天仍然保有投票权的玩家（可多选）",
                "_timeout_log_message": f"{scapegoat_seat}号替罪羊超时，系统将按规则自动指定下一天投票权",
            })
            if response:
                allowed = list(response.get("allowed_voters") or [])
            else:
                validation = validate_automatic_payload(
                    self,
                    scapegoat.seat,
                    "scapegoat",
                    {"allowed_voters": alive_others[:1]},
                    source=ActionSource.TIMEOUT,
                )
                allowed = list(validation.payload.get("allowed_voters") or []) if validation else []
        else:
            validation = validate_automatic_payload(
                self,
                scapegoat.seat,
                "scapegoat",
                {"allowed_voters": alive_others[: max(1, min(2, len(alive_others)))]},
            )
            allowed = list(validation.payload.get("allowed_voters") or []) if validation else []

        if not allowed:
            scapegoat.scapegoat_allow_voters = []
            self.restricted_voters_next_day = set()
            return []

        scapegoat.scapegoat_allow_voters = list(allowed)
        self.restricted_voters_next_day = set(allowed)
        self.add_log(
            "scapegoat_choice",
            f"{scapegoat_seat}号替罪羊指定下一天仅有{ '、'.join(f'{seat}号' for seat in allowed) }保有投票权。",
            seat=scapegoat_seat,
            meta={"seat": scapegoat_seat, "allowed_voters": allowed},
        )
        return allowed

    async def cupid_action(self):
        await run_cupid_action(self)

    async def wild_child_action(self):
        await run_wild_child_action(self)

    async def guard_action_with_phantom(self):
        """守卫行动 - 包含死亡角色的虚拟行动用于时间混淆"""
        await run_guard_action(self)

    async def wolf_action(self):
        """Wolves choose kill target"""
        await run_wolf_action(self)

    async def fox_action_with_phantom(self):
        """狐狸行动 - 私有邻座嗅探，若没嗅到狼人则永久失去能力"""
        await run_fox_action(self)

    async def seer_action_with_phantom(self):
        """预言家行动 - 包含死亡角色的虚拟行动"""
        await run_seer_action(self)

    async def witch_action_with_phantom(self):
        """女巫行动 - 包含死亡角色的虚拟行动"""
        await run_witch_action(self)

    async def hunter_action(self, hunter_seat: int):
        """Hunter shoots on death"""
        hunter = self.players[hunter_seat]
        candidates = [s for s in self.get_alive_seats() if s != hunter_seat]

        if not candidates:
            return

        if hunter.is_human:
            response = await self.wait_for_human(hunter_seat, "hunter", {
                "candidates": candidates,
                "message": "你是猎人，死亡时可以开枪带走一人，是否开枪？",
            })
            target = response.get("target") if response else None
        else:
            generated_target = await self.generate_ai_hunter_shot(hunter, candidates)
            validation = validate_automatic_payload(
                self,
                hunter.seat,
                "hunter",
                {"target": generated_target},
            )
            target = validation.payload.get("target") if validation else None

        if target and target in candidates:
            self.players[target].alive = False
            self.add_log(
                "hunter",
                f"猎人{hunter_seat}号开枪带走了{target}号",
                seat=hunter_seat,
                meta={"hunter": hunter_seat, "target": target},
            )
            await self.emit_state()

    async def wolf_king_action(self, wolf_king_seat: int, trigger_cause: str):
        """狼王出局时开枪带走一人。被毒/自爆/作为最后一狼出局等情况由调用方过滤。"""
        wolf_king = self.players[wolf_king_seat]
        candidates = [s for s in self.get_alive_seats() if s != wolf_king_seat]
        if not candidates:
            return

        if wolf_king.is_human:
            response = await self.wait_for_human(wolf_king_seat, "wolf_king", {
                "candidates": candidates,
                "message": "你是狼王，出局可开枪带走一人；选择目标或点击不开枪",
            })
            target = response.get("target") if response else None
        else:
            generated_target = await self.generate_ai_wolf_king_shot(wolf_king, candidates, trigger_cause)
            validation = validate_automatic_payload(
                self,
                wolf_king.seat,
                "wolf_king",
                {"target": generated_target},
            )
            target = validation.payload.get("target") if validation else None

        if target and target in candidates:
            self.add_log(
                "wolf_king",
                f"狼王{wolf_king_seat}号开枪带走了{target}号",
                seat=wolf_king_seat,
                meta={"wolf_king": wolf_king_seat, "target": target, "trigger": trigger_cause},
            )
            await self.eliminate_player(
                target,
                "wolf_king_shot",
                allow_hunter=True,
                allow_wolf_king=True,
                context={"shooter": wolf_king_seat},
            )
            await self.emit_state()

    async def beauty_action(self):
        """狼美人夜间魅惑一名玩家（不能与上次相同）。"""
        from app.domain.night.roles import run_beauty_action
        await run_beauty_action(self)

    async def white_wolf_self_explode(self, white_wolf_seat: int, target: int) -> bool:
        """白狼王白天自爆带走一人，触发后跳过当日剩余发言与投票。"""
        white_wolf = self.players.get(white_wolf_seat)
        if not white_wolf or not white_wolf.alive or white_wolf.role != Role.WHITE_WOLF:
            return False
        if target == white_wolf_seat or target not in self.get_alive_seats():
            return False

        white_wolf.white_wolf_exploded = True
        white_wolf.alive = False

        self.add_log(
            "white_wolf_explode",
            f"{white_wolf_seat}号白狼王自爆，带走了{target}号！白天提前结束。",
            seat=white_wolf_seat,
            meta={"seat": white_wolf_seat, "target": target, "action": "self_explode"},
        )

        # 白狼王自身死亡同时处理情侣殉情等连锁；不触发狼王/猎人开枪。
        lover_seat = self.players[white_wolf_seat].lover
        if lover_seat and self.players.get(lover_seat) and self.players[lover_seat].alive:
            self.players[lover_seat].alive = False
            self.add_log(
                "system",
                f"{lover_seat}号因情侣殉情而死亡。",
                meta={"seat": lover_seat, "cause": "lover_suicide", "lover_of": white_wolf_seat},
            )

        # 目标按 white_wolf_explode 死因处理；不再触发狼王开枪（同样不允许chained wolf_king_shot 形成循环）。
        await self.eliminate_player(
            target,
            "white_wolf_explode",
            allow_hunter=True,
            allow_wolf_king=False,
            context={"shooter": white_wolf_seat},
        )
        self._mark_eliminated_observers(
            [white_wolf_seat] + ([lover_seat] if lover_seat else [])
        )

        self.day_aborted = True
        await self.emit_state()
        return True

    async def maybe_white_wolf_self_explode(self, white_wolf) -> bool:
        """在白狼王自己的发言回合，提供自爆机会；返回是否已自爆。"""
        if white_wolf.role != Role.WHITE_WOLF or not white_wolf.alive:
            return False
        candidates = [s for s in self.get_alive_seats() if s != white_wolf.seat]
        if not candidates:
            return False

        if white_wolf.is_human:
            # 人类玩家通过 speech action 一并选择是否自爆（前端在选项里展示自爆按钮）。
            return False

        target = await self.generate_ai_white_wolf_explode(white_wolf, candidates)
        if target is None:
            return False
        validation = validate_automatic_payload(
            self,
            white_wolf.seat,
            "white_wolf_explode",
            {"target": target},
        )
        if not validation:
            return False
        return await self.white_wolf_self_explode(white_wolf.seat, validation.payload["target"])
