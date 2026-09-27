import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, Role
from app.domain.engine import GamePhase, Player
from app.domain.first_night import run_cupid_action, run_wild_child_action
from app.services.visible_state import build_private_player_view


class FirstNightEngineStub:
    def __init__(self):
        self.phase = GamePhase.NIGHT
        self.day_count = 0
        self.players = {}
        self.night_count = 1
        self.cupid_paired = False
        self.logs = []
        self.emits = []
        self.phantom_actions = []
        self.responses = {}
        self.automatic_action_sequence = 0
        self.config = {}
        self.ai_pair = []
        self.ai_idol = None

    def get_player_by_role_any(self, role):
        for player in self.players.values():
            if player.role == role:
                return player
        return None

    def get_alive_seats(self):
        return [seat for seat, player in self.players.items() if player.alive]

    async def wait_for_human(self, seat, action_type, options):
        return self.responses.get((seat, action_type))

    async def generate_ai_cupid_pair(self, _cupid, _candidates):
        return self.ai_pair

    async def generate_ai_wild_child_idol(self, _wild_child, _candidates):
        return self.ai_idol

    def add_log(self, log_type, content, seat=None, is_public=True, meta=None, audience=None):
        if audience is not None:
            raw_scopes = audience if isinstance(audience, list) else [audience]
            is_public = any(
                scope == "public" or (isinstance(scope, dict) and scope.get("type") == "public")
                for scope in raw_scopes
            )
        self.logs.append(
            {
                "type": log_type,
                "content": content,
                "seat": seat,
                "is_public": is_public,
                "audience": audience,
                "meta": meta or {},
            }
        )

    async def emit(self, event, data, to_seat=None):
        self.emits.append({"event": event, "data": data, "to_seat": to_seat})

    async def emit_private_role_update(self, seat):
        await self.emit(
            "private_role_update",
            build_private_player_view(self, seat),
            to_seat=seat,
        )

    def add_phantom_action(self, role, seat, action_type, target, decision, night):
        self.phantom_actions.append(
            {
                "role": role,
                "seat": seat,
                "action_type": action_type,
                "target": target,
                "decision": decision,
                "night": night,
            }
        )


class GameFirstNightTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_cupid_action_pairs_requested_players_and_emits_lover_info(self):
        engine = FirstNightEngineStub()
        engine.players = {
            1: Player(seat=1, role=Role.CUPID, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }
        engine.responses[(1, "cupid")] = {"pair": [2, 3]}

        await run_cupid_action(engine)

        self.assertTrue(engine.cupid_paired)
        self.assertEqual(engine.players[2].lover, 3)
        self.assertEqual(engine.players[3].lover, 2)
        self.assertTrue(any(log["type"] == "cupid_action" for log in engine.logs))
        lover_log = next(log for log in engine.logs if log["type"] == "lover_link")
        self.assertEqual(
            lover_log["audience"],
            [{"type": "lovers", "seats": [2, 3]}, {"type": "god"}],
        )
        self.assertEqual(
            [emit["event"] for emit in engine.emits],
            ["lover_info", "private_role_update", "lover_info", "private_role_update"],
        )
        private_updates = [emit for emit in engine.emits if emit["event"] == "private_role_update"]
        self.assertEqual(private_updates[0]["data"]["lover"], 3)
        self.assertEqual(private_updates[1]["data"]["lover"], 2)

    async def test_run_cupid_action_records_dead_ai_phantom_decision(self):
        engine = FirstNightEngineStub()
        engine.ai_pair = [2, 3]
        engine.players = {
            1: Player(seat=1, role=Role.CUPID, camp=Camp.GOOD, is_human=False, alive=False),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        await run_cupid_action(engine)

        self.assertFalse(engine.cupid_paired)
        self.assertEqual(len(engine.phantom_actions), 1)
        self.assertEqual(engine.phantom_actions[0]["role"], "丘比特")

    async def test_run_cupid_action_hides_partner_identity_when_configured(self):
        engine = FirstNightEngineStub()
        engine.config = {
            "rules": {
                "lovers": {
                    "know_each_other_seat": False,
                    "reveal_role_to_each_other": True,
                }
            }
        }
        engine.players = {
            1: Player(seat=1, role=Role.CUPID, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }
        engine.responses[(1, "cupid")] = {"pair": [2, 3]}

        await run_cupid_action(engine)

        lover_logs = [log for log in engine.logs if log["type"] == "lover_link"]
        self.assertEqual(len(lover_logs), 2)
        self.assertTrue(all("2号" not in log["content"] and "3号" not in log["content"] for log in lover_logs))
        self.assertTrue(all("pair" not in log["meta"] for log in lover_logs))
        self.assertEqual(
            [log["audience"] for log in lover_logs],
            [
                [{"type": "seat", "seats": [2]}, {"type": "god"}],
                [{"type": "seat", "seats": [3]}, {"type": "god"}],
            ],
        )
        lover_info = [emit["data"] for emit in engine.emits if emit["event"] == "lover_info"]
        self.assertEqual(lover_info, [{"lover_hidden": True}, {"lover_hidden": True}])
        private_updates = [emit["data"] for emit in engine.emits if emit["event"] == "private_role_update"]
        self.assertTrue(all(update.get("lover_hidden") for update in private_updates))
        self.assertTrue(all("lover" not in update and "lover_role" not in update for update in private_updates))

    async def test_run_cupid_action_does_not_randomly_pair_after_human_timeout(self):
        engine = FirstNightEngineStub()
        engine.players = {
            1: Player(seat=1, role=Role.CUPID, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        await run_cupid_action(engine)

        self.assertFalse(engine.cupid_paired)
        self.assertIsNone(engine.players[2].lover)
        self.assertIsNone(engine.players[3].lover)

    async def test_run_cupid_action_validates_ai_pair_before_applying(self):
        engine = FirstNightEngineStub()
        engine.ai_pair = [2, 3]
        engine.players = {
            1: Player(seat=1, role=Role.CUPID, camp=Camp.GOOD, is_human=False),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        await run_cupid_action(engine)

        self.assertTrue(engine.cupid_paired)
        self.assertTrue(any(log["type"] == "cupid_action" for log in engine.logs))
        lover_log = next(log for log in engine.logs if log["type"] == "lover_link")
        pair = lover_log["meta"]["pair"]
        self.assertEqual(
            lover_log["audience"],
            [{"type": "lovers", "seats": pair}, {"type": "god"}],
        )

    async def test_run_wild_child_action_sets_idol_and_emits_private_info(self):
        engine = FirstNightEngineStub()
        engine.players = {
            4: Player(seat=4, role=Role.WILD_CHILD, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }
        engine.responses[(4, "wild_child")] = {"target": 2}

        await run_wild_child_action(engine)

        self.assertEqual(engine.players[4].idol, 2)
        self.assertTrue(any(log["type"] == "wild_child_action" for log in engine.logs))
        self.assertEqual(
            engine.emits[0],
            {
                "event": "wild_child_info",
                "data": {"idol": 2, "wild_child_model": 2},
                "to_seat": 4,
            },
        )
        self.assertEqual(engine.emits[1]["event"], "private_role_update")
        self.assertEqual(engine.emits[1]["data"]["wild_child_model"], 2)

    async def test_run_wild_child_action_does_not_randomly_choose_after_human_timeout(self):
        engine = FirstNightEngineStub()
        engine.players = {
            4: Player(seat=4, role=Role.WILD_CHILD, camp=Camp.GOOD, is_human=True),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        await run_wild_child_action(engine)

        self.assertIsNone(engine.players[4].idol)
        self.assertFalse(any(log["type"] == "wild_child_action" for log in engine.logs))

    async def test_run_wild_child_action_rejects_invalid_ai_choice_before_applying(self):
        engine = FirstNightEngineStub()
        engine.players = {
            4: Player(seat=4, role=Role.WILD_CHILD, camp=Camp.GOOD, is_human=False),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
            3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False),
        }

        engine.ai_idol = 99
        await run_wild_child_action(engine)

        self.assertIsNone(engine.players[4].idol)
        rejection = next(log for log in engine.logs if log["type"] == "action_rejected")
        self.assertFalse(rejection["is_public"])
        self.assertEqual(rejection["meta"]["action_type"], "wild_child")
        self.assertNotIn("payload", rejection["meta"])

    async def test_run_wild_child_action_skips_when_idol_already_set(self):
        engine = FirstNightEngineStub()
        engine.players = {
            4: Player(seat=4, role=Role.WILD_CHILD, camp=Camp.GOOD, is_human=True, idol=2),
            2: Player(seat=2, role=Role.VILLAGER, camp=Camp.GOOD, is_human=False),
        }

        await run_wild_child_action(engine)

        self.assertEqual(engine.logs, [])
        self.assertEqual(engine.emits, [])


if __name__ == "__main__":
    unittest.main()
