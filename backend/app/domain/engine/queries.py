"""GameEngine 查询与派生状态 mixin。"""

from typing import Any, Dict, List, Optional

from app.domain.ai_context import (
    build_context_for_player as summarize_player_context,
    build_system_prompt as build_ai_system_prompt,
)
from app.domain.catalog import Camp, Role
from app.domain.day_ai import build_day_vote_scores
from app.domain.lovers import describe_lover_knowledge, lovers_know_each_other_seat
from app.domain.log_audience import private_audience_with_god
from app.domain.resolution import (
    EffectiveObjective,
    awaken_wild_children,
    determine_winner,
    get_effective_objective,
    should_disable_powers_for_elder,
)
from app.domain.review import build_day_summary as summarize_day_state
from app.domain.review import build_public_claim_summary as summarize_public_claims
from .state import Player


class _QueriesMixin:
    def build_public_claim_summary(self) -> Dict[str, List[int]]:
        return summarize_public_claims(self.logs, self.get_alive_seats())

    def build_vote_scores(self, player: Player, candidates: List[int], current_votes: Dict[int, int]) -> Dict[int, int]:
        """Heuristic score for day voting to reduce blind dogpiles."""
        objective = self.get_effective_objective(player)
        return build_day_vote_scores(
            player=player,
            candidates=candidates,
            current_votes=current_votes,
            claims=self.build_public_claim_summary(),
            logs=self.logs,
            day_count=self.day_count,
            total_players=self.total_players,
            get_neighbor_triplet=self.get_neighbor_triplet,
            alive_wolf_seats=[ally.seat for ally in self.get_alive_wolves()],
            objective_key=objective.key,
            allied_seats=(
                objective.allied_seats
                if lovers_know_each_other_seat(self.config)
                else ()
            ),
        )

    def build_day_summary(self) -> Dict[str, Any]:
        return summarize_day_state(
            logs=self.logs,
            alive_seats=self.get_alive_seats(),
            day_count=self.day_count,
            phase=self.phase.value,
        )

    def get_alive_seats(self) -> List[int]:
        return [s for s, p in self.players.items() if p.alive]

    def get_alive_wolves(self) -> List[Player]:
        return [p for p in self.players.values() if p.alive and p.camp == Camp.WOLF]

    def get_alive_goods(self) -> List[Player]:
        return [p for p in self.players.values() if p.alive and p.camp == Camp.GOOD]

    def get_player_by_role(self, role: Role) -> Optional[Player]:
        for p in self.players.values():
            if p.role == role and p.alive:
                return p
        return None

    def check_winner(self) -> Optional[str]:
        """Check if game has ended"""
        return determine_winner(self.players, self.angel_victory_seat, self.config)

    def get_effective_objective(self, player: Player) -> EffectiveObjective:
        return get_effective_objective(player, self)

    def get_ai_hostile_candidates(self, player: Player, candidates: List[int]) -> List[int]:
        """AI 的攻击性行动不得把情侣第三方同伴当作目标。"""
        objective = self.get_effective_objective(player)
        if objective.key != "lovers" or not lovers_know_each_other_seat(self.config):
            return list(candidates)
        allied = set(objective.allied_seats)
        return [seat for seat in candidates if seat not in allied]

    def disable_good_powers(self) -> None:
        if self.powers_disabled:
            return
        self.powers_disabled = True
        self.add_log("system", "长老以非狼人袭击的方式死亡，村庄神职能力失效。")

    def should_disable_powers_for_elder(self, cause: str) -> bool:
        return should_disable_powers_for_elder(cause, self.config)

    def get_rule(self, path: str, default: Any = None) -> Any:
        from app.services.rules import get_rule_from_config

        return get_rule_from_config(self.config, path, default)

    async def awaken_wild_children_for_idol(self, dead_seat: int) -> list[int]:
        awakened = awaken_wild_children(self.players, dead_seat)
        for seat in awakened:
            self.add_log(
                "wild_child_awaken",
                f"{seat}号野孩子因榜样死亡转入狼人阵营",
                seat=seat,
                audience=private_audience_with_god("seat", [seat]),
                meta={"seat": seat, "idol": dead_seat, "action": "awaken"},
            )
            await self.emit(
                "wild_child_awakened",
                {"idol": dead_seat, "camp": Camp.WOLF.value},
                to_seat=seat,
            )
            await self.emit_private_role_update(seat)
        return awakened

    def get_player_by_role_any(self, role: Role) -> Optional[Player]:
        """获取某角色的玩家（无论死活）"""
        for p in self.players.values():
            if p.role == role:
                return p
        return None

    def get_neighbor_triplet(self, center_seat: int) -> list[int]:
        ordered = sorted(self.players.keys())
        if center_seat not in ordered:
            return [center_seat]
        if len(ordered) <= 2:
            return ordered
        idx = ordered.index(center_seat)
        left = ordered[(idx - 1) % len(ordered)]
        right = ordered[(idx + 1) % len(ordered)]
        return [left, center_seat, right]

    def build_system_prompt(self, player: Player) -> str:
        return build_ai_system_prompt(
            player,
            self.get_effective_objective(player),
            describe_lover_knowledge(player, self.players, self.config),
        )

    def build_context_for_player(self, player: Player) -> str:
        return summarize_player_context(
            player=player,
            day_count=self.day_count,
            night_count=self.night_count,
            alive_seats=self.get_alive_seats(),
            logs=self.logs,
            claim_summary=self.build_public_claim_summary(),
        )
