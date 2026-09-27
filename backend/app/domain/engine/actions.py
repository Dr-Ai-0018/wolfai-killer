"""玩家行动与出局连锁 mixin。"""

from typing import Any, Dict, Optional

from app.domain.catalog import Role
from app.domain.action_pipeline import ActionSource, validate_automatic_payload
from app.domain.engine.controller import Controller
from app.domain.elimination import SettlementEvent, SettlementQueue, build_settlement_event
from app.domain.first_night import run_cupid_action, run_wild_child_action
from app.domain.log_audience import private_audience_with_god
from app.domain.night.roles import run_fox_action, run_guard_action, run_seer_action, run_witch_action, run_wolf_action


class _ActionsMixin:
    def _mark_eliminated_observers(self, eliminated: list[int]) -> list[int]:
        entered_afterlife: list[int] = []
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
            entered_afterlife.append(eliminated_seat)
        return entered_afterlife

    async def settle_elimination_events(self, events: list[SettlementEvent]) -> list[int]:
        """结算一批死亡事件；嵌套死亡只追加到当前队列，不递归改状态。"""
        active_queue = getattr(self, "_active_settlement_queue", None)
        if active_queue is not None:
            active_queue.enqueue_followups(events)
            return []

        queue = SettlementQueue(self)
        self._active_settlement_queue = queue
        queue.enqueue_initial(events)
        try:
            eliminated = await queue.run()
        finally:
            self._active_settlement_queue = None

        entered_afterlife = self._mark_eliminated_observers(eliminated)
        for seat in entered_afterlife:
            self.add_log(
                "afterlife_entered",
                "你已进入冥界观察视角：可以查看公开信息和已授权给本座位的私密历史，但不会看到存活阵营的后续密谋或上帝审计。",
                seat=seat,
                audience=private_audience_with_god("afterlife", [seat]),
                meta={"seat": seat, "controller": Controller.OBSERVER_DEAD.value},
            )
        await self._maybe_snapshot()
        return eliminated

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
        event = build_settlement_event(
            self,
            seat,
            cause,
            allow_hunter=allow_hunter,
            allow_wolf_king=allow_wolf_king,
            context=context,
        )
        return await self.settle_elimination_events([event])

    async def scapegoat_choose_voters(self, scapegoat_seat: int, *, was_human: Optional[bool] = None) -> list[int]:
        scapegoat = self.players[scapegoat_seat]
        alive_others = [seat for seat in self.get_alive_seats() if seat != scapegoat_seat]
        allowed: list[int] = []

        if not alive_others:
            scapegoat.scapegoat_allow_voters = []
            self.restricted_voters_next_day = set()
            return []

        is_human_controller = scapegoat.is_human if was_human is None else was_human
        if is_human_controller:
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
            settlement_active = getattr(self, "_active_settlement_queue", None) is not None
            self.add_log(
                "hunter",
                f"猎人{hunter_seat}号开枪带走了{target}号",
                seat=hunter_seat,
                meta={"hunter": hunter_seat, "target": target},
            )
            await self.eliminate_player(
                target,
                "hunter_shot",
                allow_hunter=True,
                allow_wolf_king=True,
                context={"shooter": hunter_seat},
            )
            if not settlement_active:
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
            settlement_active = getattr(self, "_active_settlement_queue", None) is not None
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
            if not settlement_active:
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

        self.add_log(
            "white_wolf_explode",
            f"{white_wolf_seat}号白狼王自爆，带走了{target}号！白天提前结束。",
            seat=white_wolf_seat,
            meta={"seat": white_wolf_seat, "target": target, "action": "self_explode"},
        )

        # 自爆者、情侣殉情与被带走目标全部进入同一结算队列。
        await self.settle_elimination_events(
            [
                SettlementEvent(
                    target=white_wolf_seat,
                    reason="white_wolf_self_explode",
                    source_seat=white_wolf_seat,
                    source_role=white_wolf.role.value,
                    trigger_death_skill=False,
                    allow_hunter=False,
                    allow_wolf_king=False,
                    context={"target": target},
                ),
                SettlementEvent(
                    target=target,
                    reason="white_wolf_explode",
                    source_seat=white_wolf_seat,
                    source_role=white_wolf.role.value,
                    trigger_death_skill=True,
                    allow_hunter=True,
                    allow_wolf_king=False,
                    context={"shooter": white_wolf_seat},
                ),
            ]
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
