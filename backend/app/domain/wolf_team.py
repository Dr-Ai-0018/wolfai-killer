"""狼队共同决策协议。"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from app.domain.action_pipeline import validate_automatic_payload
from app.domain.catalog import Role


@dataclass(frozen=True)
class WolfIntent:
    seat: int
    target: Optional[int]
    submitted: bool = False
    explicit_skip: bool = False


@dataclass(frozen=True)
class WolfTeamDecision:
    target: Optional[int]
    resolution: str
    leader_seat: int
    counts: Dict[int, int]
    intents: Tuple[WolfIntent, ...]

    def to_log_meta(self) -> Dict[str, Any]:
        """只输出狼队可安全共享的聚合信息，不暴露实际控制器。"""

        return {
            "resolution": self.resolution,
            "intent_counts": {str(target): count for target, count in sorted(self.counts.items())},
            "submitted_count": sum(1 for intent in self.intents if intent.submitted),
            "skip_count": sum(1 for intent in self.intents if intent.explicit_skip),
        }


class WolfTeamDecisionProtocol:
    """收集每只存活狼的独立意向，并按配置聚合为本夜狼刀。"""

    _ROLE_PRIORITY = {
        Role.WOLF_KING: 0,
        Role.WHITE_WOLF: 1,
        Role.BEAUTY: 2,
        Role.WOLF: 3,
    }

    def __init__(self, engine: Any, wolves: Sequence[Any], candidates: Sequence[int]):
        self.engine = engine
        self.wolves = tuple(sorted(wolves, key=lambda wolf: wolf.seat))
        self.candidates = tuple(dict.fromkeys(int(seat) for seat in candidates))
        self.allow_skip = bool(self._rule("wolf_team.allow_skip", True))
        self.human_final_confirm = bool(self._rule("wolf_team.human_final_confirm", True))
        self.random_fallback = bool(self._rule("wolf_team.random_fallback", False))
        self.decision_rule = str(self._rule("wolf_team.decision_rule", "majority"))
        self.tie_breaker = str(self._rule("wolf_team.tie_breaker", "leader"))
        self.leader = self._select_leader()

    def _rule(self, path: str, default: Any) -> Any:
        getter = getattr(self.engine, "get_rule", None)
        if callable(getter):
            return getter(path, default)
        current: Any = getattr(self.engine, "config", {}).get("rules", {})
        for part in path.split("."):
            if not isinstance(current, dict) or part not in current:
                return default
            current = current[part]
        return current

    def _select_leader(self) -> Any:
        policy = str(self._rule("wolf_team.leader_policy", "lowest_seat"))
        if policy == "role_priority":
            return min(
                self.wolves,
                key=lambda wolf: (self._ROLE_PRIORITY.get(wolf.role, 99), wolf.seat),
            )
        return self.wolves[0]

    @staticmethod
    def _suggestion_summary(intents: Iterable[WolfIntent]) -> List[Dict[str, int]]:
        counts = Counter(
            intent.target
            for intent in intents
            if intent.submitted and intent.target is not None
        )
        return [
            {"target": target, "count": count}
            for target, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        ]

    async def _collect_ai_intents(self, ai_wolves: Sequence[Any]) -> List[WolfIntent]:
        intents: List[WolfIntent] = []
        for wolf in ai_wolves:
            ordered_team = [wolf, *(teammate for teammate in self.wolves if teammate.seat != wolf.seat)]
            generated = await self.engine.generate_ai_wolf_action(ordered_team, list(self.candidates))
            if generated is None:
                intents.append(WolfIntent(wolf.seat, None))
                continue
            validation = validate_automatic_payload(
                self.engine,
                wolf.seat,
                "wolf",
                {"target": generated},
            )
            target = validation.payload.get("target") if validation else None
            intents.append(WolfIntent(wolf.seat, target, submitted=target is not None))
        return intents

    async def _collect_human_intent(
        self,
        wolf: Any,
        collected: Sequence[WolfIntent],
        *,
        final_confirm: bool,
    ) -> WolfIntent:
        response = await self.engine.wait_for_human(
            wolf.seat,
            "wolf",
            {
                "candidates": list(self.candidates),
                "teammates": [teammate.seat for teammate in self.wolves if teammate.seat != wolf.seat],
                "team_suggestions": self._suggestion_summary(collected),
                "allow_skip": self.allow_skip,
                "final_confirm": final_confirm,
                "message": (
                    "请参考狼队意见，最终确认今晚击杀目标；也可以选择空刀"
                    if final_confirm and self.allow_skip
                    else "请提交今晚的狼刀意向"
                ),
                "_timeout_log_message": f"{wolf.seat}号狼队成员未在时限内提交有效意向",
            },
        )
        if not isinstance(response, dict):
            return WolfIntent(wolf.seat, None)
        if response.get("skip") is True and self.allow_skip:
            return WolfIntent(wolf.seat, None, submitted=True, explicit_skip=True)
        target = response.get("target")
        if isinstance(target, int) and target in self.candidates:
            return WolfIntent(wolf.seat, target, submitted=True)
        return WolfIntent(wolf.seat, None)

    def _fallback_without_opinion(self, intents: Sequence[WolfIntent]) -> WolfTeamDecision:
        if self.random_fallback and self.candidates:
            return WolfTeamDecision(
                random.choice(list(self.candidates)),
                "random_fallback",
                self.leader.seat,
                {},
                tuple(intents),
            )
        return WolfTeamDecision(None, "no_valid_opinion", self.leader.seat, {}, tuple(intents))

    def _aggregate(self, intents: Sequence[WolfIntent]) -> WolfTeamDecision:
        submitted_intents = [intent for intent in intents if intent.submitted]
        if not submitted_intents:
            return self._fallback_without_opinion(intents)

        counts = Counter(
            intent.target
            for intent in submitted_intents
            if intent.target is not None
        )
        choice_counts = Counter(intent.target for intent in submitted_intents)
        leader_intent = next(
            (intent for intent in submitted_intents if intent.seat == self.leader.seat),
            None,
        )
        if self.decision_rule == "leader" and leader_intent is not None:
            return WolfTeamDecision(
                leader_intent.target,
                "leader_decision",
                self.leader.seat,
                dict(counts),
                tuple(intents),
            )

        max_count = max(choice_counts.values())
        top_choices = [choice for choice, count in choice_counts.items() if count == max_count]
        if len(top_choices) == 1:
            target = top_choices[0]
            return WolfTeamDecision(
                target,
                "majority_skip" if target is None else "majority",
                self.leader.seat,
                dict(counts),
                tuple(intents),
            )

        if self.tie_breaker == "no_kill":
            target = None
            resolution = "tie_no_kill"
        elif self.tie_breaker == "leader" and leader_intent and leader_intent.target in top_choices:
            target = leader_intent.target
            resolution = "tie_leader"
        else:
            numeric_targets = sorted(choice for choice in top_choices if choice is not None)
            target = numeric_targets[0] if numeric_targets else None
            resolution = "tie_lowest_target" if target is not None else "tie_no_kill"
        return WolfTeamDecision(
            target,
            resolution,
            self.leader.seat,
            dict(counts),
            tuple(intents),
        )

    async def decide(self) -> WolfTeamDecision:
        human_wolves = [wolf for wolf in self.wolves if wolf.is_human]
        ai_wolves = [wolf for wolf in self.wolves if not wolf.is_human]
        intents = await self._collect_ai_intents(ai_wolves)

        if len(human_wolves) == 1 and self.human_final_confirm:
            human_intent = await self._collect_human_intent(
                human_wolves[0],
                intents,
                final_confirm=True,
            )
            intents.append(human_intent)
            if human_intent.submitted:
                return WolfTeamDecision(
                    human_intent.target,
                    "single_human_skip" if human_intent.explicit_skip else "single_human_confirm",
                    self.leader.seat,
                    dict(Counter(intent.target for intent in intents if intent.target is not None)),
                    tuple(intents),
                )
            return self._aggregate(intents)

        for human_wolf in human_wolves:
            intents.append(
                await self._collect_human_intent(
                    human_wolf,
                    intents,
                    final_confirm=False,
                )
            )
        return self._aggregate(intents)
