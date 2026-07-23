import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, Role
from app.domain.engine import Player
from app.domain.lovers import (
    build_lover_private_payload,
    describe_lover_knowledge,
    forbidden_lover_vote_targets,
)
from app.services.rules import DEFAULT_RULES


class LoverRulesTests(unittest.TestCase):
    def setUp(self):
        self.players = {
            1: Player(1, Role.SEER, Camp.GOOD, lover=2),
            2: Player(2, Role.WOLF, Camp.WOLF, lover=1),
            3: Player(3, Role.VILLAGER, Camp.GOOD),
        }

    def test_default_rules_preserve_current_seat_visibility_and_mutual_vote_legality(self):
        self.assertEqual(
            DEFAULT_RULES["lovers"],
            {
                "can_vote_each_other": True,
                "know_each_other_seat": True,
                "reveal_role_to_each_other": False,
                "mixed_camp_becomes_third_party": True,
            },
        )
        self.assertEqual(build_lover_private_payload(self.players[1], self.players, {}), {"lover": 2})
        self.assertEqual(forbidden_lover_vote_targets(self.players[1], self.players, {}), set())
        self.assertIn("情侣是2号", describe_lover_knowledge(self.players[1], self.players, {}) or "")
        self.assertNotIn("狼人", describe_lover_knowledge(self.players[1], self.players, {}) or "")

    def test_hidden_seat_does_not_leak_partner_or_role(self):
        config = {
            "rules": {
                "lovers": {
                    "know_each_other_seat": False,
                    "reveal_role_to_each_other": True,
                }
            }
        }

        self.assertEqual(
            build_lover_private_payload(self.players[1], self.players, config),
            {"lover_hidden": True},
        )
        knowledge = describe_lover_knowledge(self.players[1], self.players, config) or ""
        self.assertIn("不会告诉你对方的座位或身份", knowledge)
        self.assertNotIn("2号", knowledge)
        self.assertNotIn("狼人", knowledge)

        config["rules"]["lovers"]["can_vote_each_other"] = False
        self.assertEqual(
            forbidden_lover_vote_targets(self.players[1], self.players, config),
            set(),
            "隐藏情侣座位时不能通过候选列表反向暴露伴侣",
        )

    def test_role_reveal_and_vote_ban_are_independent_rules(self):
        config = {
            "rules": {
                "lovers": {
                    "can_vote_each_other": False,
                    "know_each_other_seat": True,
                    "reveal_role_to_each_other": True,
                }
            }
        }

        self.assertEqual(
            build_lover_private_payload(self.players[1], self.players, config),
            {"lover": 2, "lover_role": Role.WOLF.value},
        )
        self.assertEqual(forbidden_lover_vote_targets(self.players[1], self.players, config), {2})
        knowledge = describe_lover_knowledge(self.players[1], self.players, config) or ""
        self.assertIn("2号", knowledge)
        self.assertIn(Role.WOLF.value, knowledge)

    def test_one_way_stale_pointer_is_not_treated_as_valid_relationship(self):
        self.players[2].lover = None

        self.assertEqual(build_lover_private_payload(self.players[1], self.players, {}), {})
        self.assertEqual(forbidden_lover_vote_targets(self.players[1], self.players, {}), set())


if __name__ == "__main__":
    unittest.main()
