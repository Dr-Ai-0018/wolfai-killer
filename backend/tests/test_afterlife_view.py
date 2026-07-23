import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, Role
from app.domain.engine import Controller, GameEngine, GamePhase, Player
from app.domain.log_audience import filter_logs_for_viewer, private_audience_with_god
from app.services.visible_state import build_visible_state_for_seat
from app.services.ws_messages import build_connected_payload


def make_engine(game_id: str) -> GameEngine:
    return GameEngine(
        game_id,
        {"api": {"base_url": "https://example.test", "api_key": "sk-test"}},
    )


class AfterlifeViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_dead_observer_keeps_public_own_history_and_afterlife_only(self):
        engine = make_engine("afterlife-contract")
        engine.phase = GamePhase.VOTE
        engine.players = {
            1: Player(1, Role.VILLAGER, Camp.GOOD, is_human=True),
            2: Player(2, Role.WOLF, Camp.WOLF),
            3: Player(3, Role.VILLAGER, Camp.GOOD),
        }
        engine.add_log("public", "public history")
        engine.add_log(
            "seat-private",
            "own private history",
            audience=private_audience_with_god("seat", [1]),
        )
        engine.add_log(
            "wolf-private",
            "live wolf plan",
            audience=private_audience_with_god("wolf_team", [1, 2]),
        )
        engine.add_log(
            "lover-private",
            "live lover plan",
            audience=private_audience_with_god("lovers", [1, 3]),
        )
        engine.add_log("god-private", "god audit", audience="god")
        engine.waiting_for_human = 1
        engine.human_action_type = "vote"
        engine.human_action_options = {"candidates": [2, 3]}
        engine.human_action_phase_id = "vote:1:0:vote:1"

        await engine.eliminate_player(1, "vote", allow_hunter=False, allow_wolf_king=False)

        self.assertEqual(engine.players[1].controller, Controller.OBSERVER_DEAD)
        state = build_visible_state_for_seat(engine, 1)
        self.assertEqual(state["viewer_mode"], "afterlife")
        self.assertIsNone(state["human_action_type"])
        self.assertEqual(state["human_action_options"], {})
        self.assertIsNone(state["human_action_phase_id"])
        contents = [log["content"] for log in state["logs"]]
        self.assertIn("public history", contents)
        self.assertIn("own private history", contents)
        self.assertTrue(any("进入冥界观察视角" in content for content in contents))
        self.assertNotIn("live wolf plan", contents)
        self.assertNotIn("live lover plan", contents)
        self.assertNotIn("god audit", contents)

        public_contents = [
            log["content"] for log in filter_logs_for_viewer(engine.logs)
        ]
        self.assertNotIn("own private history", public_contents)
        self.assertFalse(any("进入冥界观察视角" in content for content in public_contents))
        god_contents = [
            log["content"] for log in filter_logs_for_viewer(engine.logs, is_god=True)
        ]
        self.assertIn("god audit", god_contents)
        self.assertIn("live wolf plan", god_contents)

        connected = build_connected_payload(engine, 1, engine.players[1])
        self.assertEqual(connected["data"]["controller"], Controller.OBSERVER_DEAD.value)
        self.assertEqual(connected["data"]["game_state"]["viewer_mode"], "afterlife")

        restored = GameEngine.from_snapshot(engine.to_snapshot(), engine.config)
        self.assertEqual(build_visible_state_for_seat(restored, 1)["viewer_mode"], "afterlife")

    async def test_role_and_team_logs_use_precise_live_audiences(self):
        guard_engine = make_engine("seat-audience")
        guard_engine.players = {
            1: Player(1, Role.GUARD, Camp.GOOD, is_human=True),
            2: Player(2, Role.VILLAGER, Camp.GOOD),
            3: Player(3, Role.WOLF, Camp.WOLF),
        }

        async def guard_response(_seat, action_type, _options, timeout=120):
            self.assertEqual(action_type, "guard")
            return {"target": 2}

        guard_engine.wait_for_human = guard_response  # type: ignore[method-assign]
        await guard_engine.guard_action_with_phantom()
        guard_log = next(log for log in guard_engine.logs if log["type"] == "guard_action")
        self.assertEqual(
            guard_log["audience"],
            [{"type": "seat", "seats": [1]}, {"type": "god"}],
        )
        self.assertEqual(len(filter_logs_for_viewer([guard_log], seat=1)), 1)
        self.assertEqual(filter_logs_for_viewer([guard_log], seat=2), [])

        wolf_engine = make_engine("wolf-team-audience")
        wolf_engine.players = {
            1: Player(1, Role.WOLF, Camp.WOLF, is_human=True),
            2: Player(2, Role.WOLF_KING, Camp.WOLF),
            3: Player(3, Role.VILLAGER, Camp.GOOD),
        }

        async def wolf_response(_seat, action_type, _options, timeout=120):
            self.assertEqual(action_type, "wolf")
            return {"target": 3}

        async def wolf_ai_suggestion(_wolves, _candidates):
            return 3

        wolf_engine.wait_for_human = wolf_response  # type: ignore[method-assign]
        wolf_engine.generate_ai_wolf_action = wolf_ai_suggestion  # type: ignore[method-assign]
        await wolf_engine.wolf_action()
        wolf_log = next(log for log in wolf_engine.logs if log["type"] == "wolf_action")
        self.assertEqual(
            wolf_log["audience"],
            [{"type": "wolf_team", "seats": [1, 2]}, {"type": "god"}],
        )
        self.assertEqual(wolf_log["meta"]["resolution"], "single_human_confirm")
        self.assertEqual(len(filter_logs_for_viewer([wolf_log], seat=1)), 1)
        self.assertEqual(len(filter_logs_for_viewer([wolf_log], seat=2)), 1)
        self.assertEqual(filter_logs_for_viewer([wolf_log], seat=3), [])

        wolf_engine.observer_dead_seats.add(1)
        self.assertEqual(
            filter_logs_for_viewer([wolf_log], seat=1, observer_dead_seats=wolf_engine.observer_dead_seats),
            [],
        )


if __name__ == "__main__":
    unittest.main()
