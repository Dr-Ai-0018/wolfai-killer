import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, PERSONALITIES, Role
from app.domain.engine import GameEngine, Player
from app.domain.resolution import WINNER_PRIORITY, determine_winner, get_effective_objective


def player(seat: int, role: Role, camp: Camp, *, lover=None) -> Player:
    return Player(
        seat=seat,
        role=role,
        camp=camp,
        lover=lover,
        personality=PERSONALITIES[(seat - 1) % len(PERSONALITIES)],
        model_name="gpt-test",
    )


def make_engine(game_id: str = "test-objective", config=None) -> GameEngine:
    engine = GameEngine(game_id, config or {})

    async def broadcast(_event, _data, to_seat=None):
        return None

    engine.set_broadcast(broadcast)
    return engine


class EffectiveObjectiveTests(unittest.TestCase):
    def test_winner_priority_is_fixed(self):
        self.assertEqual(WINNER_PRIORITY, ("angel", "lovers", "wolves", "goods"))

    def test_mixed_camp_lovers_become_third_party_objective(self):
        engine = make_engine()
        engine.players = {
            1: player(1, Role.WOLF, Camp.WOLF, lover=2),
            2: player(2, Role.SEER, Camp.GOOD, lover=1),
            3: player(3, Role.VILLAGER, Camp.GOOD),
        }

        wolf_lover = get_effective_objective(engine.players[1], engine)
        good_lover = get_effective_objective(engine.players[2], engine)

        self.assertEqual(wolf_lover.key, "lovers")
        self.assertEqual(good_lover.key, "lovers")
        self.assertEqual(wolf_lover.winner, "情侣阵营")
        self.assertEqual(wolf_lover.allied_seats, (1, 2))
        self.assertIn("2号", wolf_lover.description)

    def test_same_camp_lovers_keep_original_objective(self):
        engine = make_engine()
        engine.players = {
            1: player(1, Role.SEER, Camp.GOOD, lover=2),
            2: player(2, Role.VILLAGER, Camp.GOOD, lover=1),
        }

        self.assertEqual(get_effective_objective(engine.players[1], engine).key, "goods")
        self.assertEqual(determine_winner(engine.players, None, engine.config), "好人阵营")

    def test_rule_can_disable_mixed_camp_third_party(self):
        engine = make_engine(
            config={"rules": {"lovers": {"mixed_camp_becomes_third_party": False}}}
        )
        engine.players = {
            1: player(1, Role.WOLF, Camp.WOLF, lover=2),
            2: player(2, Role.SEER, Camp.GOOD, lover=1),
        }

        self.assertEqual(get_effective_objective(engine.players[1], engine).key, "wolves")
        self.assertEqual(determine_winner(engine.players, None, engine.config), "狼人阵营")

    def test_angel_objective_has_priority_during_opening_window(self):
        engine = make_engine()
        engine.day_count = 1
        engine.players = {
            1: player(1, Role.ANGEL, Camp.GOOD, lover=2),
            2: player(2, Role.WOLF, Camp.WOLF, lover=1),
        }

        objective = get_effective_objective(engine.players[1], engine)

        self.assertEqual(objective.key, "angel")
        self.assertEqual(objective.winner, "天使阵营")

        engine.night_count = 2
        self.assertEqual(get_effective_objective(engine.players[1], engine).key, "lovers")

    def test_angel_victory_precedes_lovers_victory(self):
        players = {
            1: player(1, Role.ANGEL, Camp.GOOD, lover=2),
            2: player(2, Role.WOLF, Camp.WOLF, lover=1),
        }

        self.assertEqual(determine_winner(players, 1), "天使阵营")
        self.assertEqual(determine_winner(players, None), "情侣阵营")

    def test_mixed_lovers_block_premature_good_victory(self):
        players = {
            1: player(1, Role.WOLF, Camp.WOLF, lover=2),
            2: player(2, Role.SEER, Camp.GOOD, lover=1),
            3: player(3, Role.VILLAGER, Camp.GOOD),
        }

        self.assertIsNone(determine_winner(players, None))
        players[3].alive = False
        self.assertEqual(determine_winner(players, None), "情侣阵营")

    def test_mixed_lover_wolf_is_not_counted_for_wolf_parity(self):
        players = {
            1: player(1, Role.WOLF, Camp.WOLF, lover=2),
            2: player(2, Role.SEER, Camp.GOOD, lover=1),
            3: player(3, Role.WOLF, Camp.WOLF),
            4: player(4, Role.VILLAGER, Camp.GOOD),
        }

        self.assertIsNone(determine_winner(players, None))
        players[1].alive = False
        players[2].alive = False
        self.assertEqual(determine_winner(players, None), "狼人阵营")

    def test_system_prompt_uses_effective_objective_not_only_original_camp(self):
        engine = make_engine()
        engine.players = {
            1: player(1, Role.WOLF, Camp.WOLF, lover=2),
            2: player(2, Role.SEER, Camp.GOOD, lover=1),
            3: player(3, Role.VILLAGER, Camp.GOOD),
        }

        prompt = engine.build_system_prompt(engine.players[1])

        self.assertIn("原始阵营：狼人阵营", prompt)
        self.assertIn("当前有效胜利目标", prompt)
        self.assertIn("与2号共同作为情侣第三方", prompt)
        self.assertIn("你的情侣私密信息：你的情侣是2号", prompt)
        self.assertNotIn("对方真实身份是预言家", prompt)

    def test_system_prompt_obeys_lover_seat_and_role_knowledge_rules(self):
        engine = make_engine(
            config={
                "rules": {
                    "lovers": {
                        "know_each_other_seat": False,
                        "reveal_role_to_each_other": True,
                    }
                }
            }
        )
        engine.players = {
            1: player(1, Role.WOLF, Camp.WOLF, lover=2),
            2: player(2, Role.SEER, Camp.GOOD, lover=1),
            3: player(3, Role.VILLAGER, Camp.GOOD),
        }

        hidden_prompt = engine.build_system_prompt(engine.players[1])

        self.assertIn("与你的秘密情侣共同作为情侣第三方", hidden_prompt)
        self.assertIn("不会告诉你对方的座位或身份", hidden_prompt)
        self.assertNotIn("对方真实身份是预言家", hidden_prompt)
        self.assertEqual(engine.get_ai_hostile_candidates(engine.players[1], [2, 3]), [2, 3])
        hidden_scores = engine.build_vote_scores(engine.players[1], [2, 3], {})
        self.assertGreater(hidden_scores[2], -1000)

        engine.config["rules"]["lovers"]["know_each_other_seat"] = True
        revealed_prompt = engine.build_system_prompt(engine.players[1])

        self.assertIn("你的情侣是2号", revealed_prompt)
        self.assertIn("对方真实身份是预言家", revealed_prompt)
        self.assertEqual(engine.get_ai_hostile_candidates(engine.players[1], [2, 3]), [3])

    def test_vote_scores_strongly_protect_mixed_camp_lover(self):
        engine = make_engine()
        engine.total_players = 4
        engine.players = {
            1: player(1, Role.WOLF, Camp.WOLF, lover=2),
            2: player(2, Role.SEER, Camp.GOOD, lover=1),
            3: player(3, Role.WOLF, Camp.WOLF),
            4: player(4, Role.VILLAGER, Camp.GOOD),
        }

        scores = engine.build_vote_scores(engine.players[1], [2, 3, 4], {})

        self.assertLessEqual(scores[2], -1000)
        self.assertGreater(scores[3], scores[2])


class EffectiveObjectiveAITests(unittest.IsolatedAsyncioTestCase):
    async def test_ai_vote_filters_lover_even_when_model_requests_it(self):
        engine = make_engine("test-lover-vote")
        engine.total_players = 4
        engine.players = {
            1: player(1, Role.WOLF, Camp.WOLF, lover=2),
            2: player(2, Role.SEER, Camp.GOOD, lover=1),
            3: player(3, Role.WOLF, Camp.WOLF),
            4: player(4, Role.VILLAGER, Camp.GOOD),
        }
        captured = {}

        async def fake_call(_player, messages, cache_namespace="generic"):
            captured["messages"] = messages
            captured["namespace"] = cache_namespace
            return "投2号"

        engine.call_llm = fake_call  # type: ignore[method-assign]

        target = await engine.generate_ai_vote(engine.players[1], [2, 3, 4], {})

        self.assertIn(target, {3, 4})
        self.assertEqual(captured["namespace"], "day-vote")
        prompt_text = "\n".join(str(message.get("content") or "") for message in captured["messages"])
        self.assertIn("可投票目标：3, 4", prompt_text)
        self.assertIn("与2号共同作为情侣第三方", prompt_text)

    async def test_ai_wolf_leader_does_not_kill_lover(self):
        engine = make_engine("test-lover-wolf-kill")
        engine.night_count = 1
        engine.players = {
            1: player(1, Role.WOLF, Camp.WOLF, lover=2),
            2: player(2, Role.SEER, Camp.GOOD, lover=1),
            3: player(3, Role.VILLAGER, Camp.GOOD),
        }
        captured = {}

        async def fake_call(_player, messages, cache_namespace="generic"):
            captured["messages"] = messages
            return "击杀2号"

        engine.call_llm = fake_call  # type: ignore[method-assign]

        target = await engine.generate_ai_wolf_action([engine.players[1]], [2, 3])

        self.assertEqual(target, 3)
        prompt_text = "\n".join(str(message.get("content") or "") for message in captured["messages"])
        self.assertIn("存活的好人：3", prompt_text)
        self.assertIn("与2号共同作为情侣第三方", prompt_text)

    async def test_ai_witch_always_heals_mixed_camp_lover(self):
        engine = make_engine("test-lover-witch-heal")
        engine.night_count = 2
        engine.players = {
            1: player(1, Role.WITCH, Camp.GOOD, lover=2),
            2: player(2, Role.WOLF, Camp.WOLF, lover=1),
            3: player(3, Role.VILLAGER, Camp.GOOD),
        }

        async def should_not_call(*_args, **_kwargs):
            raise AssertionError("lover heal should not depend on LLM")

        engine.call_llm = should_not_call  # type: ignore[method-assign]

        self.assertTrue(await engine.generate_ai_witch_heal(engine.players[1], 2))


if __name__ == "__main__":
    unittest.main()
