import pathlib
import sys
import unittest
from unittest.mock import patch


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, Role
from app.domain.engine import GamePhase, Player
from app.domain.night.roles import run_wolf_action
from app.domain.wolf_team import WolfTeamDecisionProtocol
from app.services.rules import DEFAULT_RULES


class WolfProtocolEngineStub:
    def __init__(self, wolves, *, rules=None, ai_intents=None, human_responses=None):
        self.phase = GamePhase.NIGHT
        self.day_count = 0
        self.night_count = 1
        self.paused = False
        self.players = {
            **{wolf.seat: wolf for wolf in wolves},
            4: Player(4, Role.VILLAGER, Camp.GOOD),
            5: Player(5, Role.SEER, Camp.GOOD),
        }
        self.config = {"rules": {"wolf_team": dict(rules or {})}}
        self.ai_intents = dict(ai_intents or {})
        self.human_responses = dict(human_responses or {})
        self.wait_calls = []
        self.ai_calls = []
        self.logs = []
        self.automatic_action_sequence = 0
        self.night_kill_target = None

    def get_rule(self, path, default=None):
        current = self.config.get("rules", {})
        for part in path.split("."):
            if not isinstance(current, dict) or part not in current:
                return default
            current = current[part]
        return current

    def get_alive_seats(self):
        return [seat for seat, player in self.players.items() if player.alive]

    def get_alive_wolves(self):
        return [player for player in self.players.values() if player.alive and player.camp == Camp.WOLF]

    async def generate_ai_wolf_action(self, wolves, candidates):
        actor = wolves[0].seat
        self.ai_calls.append({"actor": actor, "team": [wolf.seat for wolf in wolves], "candidates": list(candidates)})
        return self.ai_intents.get(actor)

    async def wait_for_human(self, seat, action_type, options, timeout=120):
        self.wait_calls.append({"seat": seat, "action_type": action_type, "options": options})
        return self.human_responses.get(seat)

    def add_log(self, log_type, content, seat=None, is_public=True, meta=None, audience=None):
        self.logs.append(
            {
                "type": log_type,
                "content": content,
                "seat": seat,
                "is_public": is_public,
                "meta": meta or {},
                "audience": audience,
            }
        )


def wolf(seat, *, human=False, role=Role.WOLF):
    return Player(seat, role, Camp.WOLF, is_human=human)


class WolfTeamDecisionTests(unittest.IsolatedAsyncioTestCase):
    def test_default_rules_use_majority_and_never_randomly_kill(self):
        self.assertEqual(
            DEFAULT_RULES["wolf_team"],
            {
                "decision_rule": "majority",
                "tie_breaker": "leader",
                "leader_policy": "lowest_seat",
                "human_final_confirm": True,
                "allow_skip": True,
                "random_fallback": False,
            },
        )

    async def test_single_human_receives_ai_suggestions_and_final_confirm_wins(self):
        engine = WolfProtocolEngineStub(
            [wolf(1, human=True), wolf(2), wolf(3)],
            ai_intents={2: 4, 3: 4},
            human_responses={1: {"target": 5}},
        )

        decision = await WolfTeamDecisionProtocol(engine, engine.get_alive_wolves(), [4, 5]).decide()

        self.assertEqual(decision.target, 5)
        self.assertEqual(decision.resolution, "single_human_confirm")
        options = engine.wait_calls[0]["options"]
        self.assertEqual(options["team_suggestions"], [{"target": 4, "count": 2}])
        self.assertTrue(options["final_confirm"])
        self.assertNotIn("controller", str(options))
        self.assertNotIn("source", str(options))

    async def test_single_human_timeout_uses_ai_majority_but_explicit_skip_overrides_it(self):
        timeout_engine = WolfProtocolEngineStub(
            [wolf(1, human=True), wolf(2), wolf(3)],
            ai_intents={2: 4, 3: 4},
        )
        timeout_decision = await WolfTeamDecisionProtocol(
            timeout_engine,
            timeout_engine.get_alive_wolves(),
            [4, 5],
        ).decide()
        self.assertEqual(timeout_decision.target, 4)
        self.assertEqual(timeout_decision.resolution, "majority")

        skip_engine = WolfProtocolEngineStub(
            [wolf(1, human=True), wolf(2), wolf(3)],
            ai_intents={2: 4, 3: 4},
            human_responses={1: {"skip": True}},
        )
        skip_decision = await WolfTeamDecisionProtocol(
            skip_engine,
            skip_engine.get_alive_wolves(),
            [4, 5],
        ).decide()
        self.assertIsNone(skip_decision.target)
        self.assertEqual(skip_decision.resolution, "single_human_skip")

    async def test_multiple_humans_and_ai_use_all_independent_intents(self):
        engine = WolfProtocolEngineStub(
            [wolf(1, human=True), wolf(2, human=True), wolf(3)],
            ai_intents={3: 4},
            human_responses={1: {"target": 4}, 2: {"target": 5}},
        )

        decision = await WolfTeamDecisionProtocol(engine, engine.get_alive_wolves(), [4, 5]).decide()

        self.assertEqual(decision.target, 4)
        self.assertEqual(decision.resolution, "majority")
        self.assertEqual(decision.counts, {4: 2, 5: 1})
        self.assertEqual([call["seat"] for call in engine.wait_calls], [1, 2])

    async def test_multiple_humans_can_choose_no_kill_by_majority(self):
        engine = WolfProtocolEngineStub(
            [wolf(1, human=True), wolf(2, human=True), wolf(3)],
            ai_intents={3: 4},
            human_responses={1: {"skip": True}, 2: {"skip": True}},
        )

        decision = await WolfTeamDecisionProtocol(engine, engine.get_alive_wolves(), [4, 5]).decide()

        self.assertIsNone(decision.target)
        self.assertEqual(decision.resolution, "majority_skip")
        self.assertEqual(decision.counts, {4: 1})

    async def test_leader_rule_treats_explicit_skip_as_a_real_intent(self):
        engine = WolfProtocolEngineStub(
            [wolf(1, human=True), wolf(2, human=True), wolf(3)],
            rules={"decision_rule": "leader"},
            ai_intents={3: 4},
            human_responses={1: {"skip": True}, 2: {"target": 4}},
        )

        decision = await WolfTeamDecisionProtocol(engine, engine.get_alive_wolves(), [4, 5]).decide()

        self.assertIsNone(decision.target)
        self.assertEqual(decision.resolution, "leader_decision")

    async def test_all_ai_wolves_each_generate_intent_and_leader_breaks_tie(self):
        engine = WolfProtocolEngineStub(
            [wolf(1), wolf(2)],
            ai_intents={1: 5, 2: 4},
        )

        decision = await WolfTeamDecisionProtocol(engine, engine.get_alive_wolves(), [4, 5]).decide()

        self.assertEqual([call["actor"] for call in engine.ai_calls], [1, 2])
        self.assertEqual(decision.target, 5)
        self.assertEqual(decision.resolution, "tie_leader")

    async def test_role_priority_leader_rule_can_override_majority_mode(self):
        engine = WolfProtocolEngineStub(
            [wolf(1), wolf(2, role=Role.WOLF_KING), wolf(3)],
            rules={"decision_rule": "leader", "leader_policy": "role_priority"},
            ai_intents={1: 4, 2: 5, 3: 4},
        )

        decision = await WolfTeamDecisionProtocol(engine, engine.get_alive_wolves(), [4, 5]).decide()

        self.assertEqual(decision.leader_seat, 2)
        self.assertEqual(decision.target, 5)
        self.assertEqual(decision.resolution, "leader_decision")

    async def test_no_valid_opinion_defaults_to_no_kill_and_random_requires_opt_in(self):
        engine = WolfProtocolEngineStub([wolf(1), wolf(2)])
        decision = await WolfTeamDecisionProtocol(engine, engine.get_alive_wolves(), [4, 5]).decide()
        self.assertIsNone(decision.target)
        self.assertEqual(decision.resolution, "no_valid_opinion")

        random_engine = WolfProtocolEngineStub(
            [wolf(1), wolf(2)],
            rules={"random_fallback": True},
        )
        with patch("app.domain.wolf_team.random.choice", return_value=5):
            random_decision = await WolfTeamDecisionProtocol(
                random_engine,
                random_engine.get_alive_wolves(),
                [4, 5],
            ).decide()
        self.assertEqual(random_decision.target, 5)
        self.assertEqual(random_decision.resolution, "random_fallback")

    async def test_run_wolf_action_records_private_no_kill_decision(self):
        engine = WolfProtocolEngineStub([wolf(1), wolf(2)])

        await run_wolf_action(engine)

        self.assertIsNone(engine.night_kill_target)
        wolf_log = next(log for log in engine.logs if log["type"] == "wolf_action")
        self.assertEqual(wolf_log["meta"]["action"], "no_kill")
        self.assertEqual(wolf_log["meta"]["resolution"], "no_valid_opinion")
        self.assertEqual(wolf_log["meta"]["submitted_count"], 0)
        self.assertNotIn("leader_seat", wolf_log["meta"])
        self.assertNotIn("submitted_seats", wolf_log["meta"])
        self.assertNotIn("controller", str(wolf_log["meta"]))
        self.assertEqual(
            wolf_log["audience"],
            [{"type": "wolf_team", "seats": [1, 2]}, {"type": "god"}],
        )


if __name__ == "__main__":
    unittest.main()
