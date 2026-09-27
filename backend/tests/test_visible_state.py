import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, Role
from app.domain.engine import GameEngine, GamePhase, Player
from app.domain.engine.controller import Controller
from app.domain.log_audience import audience_scope
from app.services.visible_state import (
    build_private_player_view,
    build_visible_state_for_seat,
)


def make_engine() -> GameEngine:
    engine = GameEngine(
        "visible-state",
        {
            "api": {"base_url": "https://example.test", "api_key": "sk-test"},
            "models": ["gpt-test"],
        },
        god_mode_password="god-pass",
    )
    engine.phase = GamePhase.NIGHT
    engine.day_count = 1
    engine.night_count = 2
    engine.players = {
        1: Player(seat=1, role=Role.WITCH, camp=Camp.GOOD, is_human=True, lover=3),
        2: Player(seat=2, role=Role.WOLF, camp=Camp.WOLF, is_human=True),
        3: Player(seat=3, role=Role.WOLF, camp=Camp.WOLF, is_human=False, lover=1),
        4: Player(seat=4, role=Role.SEER, camp=Camp.GOOD, is_human=False, alive=False),
    }
    engine.waiting_for_human = 1
    engine.human_action_type = "witch_heal"
    engine.human_action_options = {"victim": 2, "candidates": [2]}
    engine.human_action_phase_id = "night:1:2:witch_heal:7"
    engine.current_action_role = "女巫"
    engine.current_action_message = "女巫请睁眼"
    engine.logs = [
        {"type": "system", "content": "public", "is_public": True},
        {"type": "wolf", "content": "secret", "is_public": False, "seat": 2},
        {"type": "witch", "content": "seat one", "audience": audience_scope("seat", [1])},
        {"type": "wolf-team", "content": "wolf team", "audience": audience_scope("wolf_team", [2, 3])},
        {"type": "lovers", "content": "lover pair", "audience": audience_scope("lovers", [1, 3])},
        {"type": "afterlife", "content": "dead chat", "audience": "afterlife"},
    ]
    engine.observer_dead_seats = {4}
    return engine


class VisibleStateTests(unittest.IsolatedAsyncioTestCase):
    def test_afterlife_seat_recovers_only_its_own_last_words_pending_action(self):
        engine = make_engine()
        engine.phase = GamePhase.VOTE
        engine.players[1].alive = False
        engine.players[1].controller = Controller.OBSERVER_DEAD
        engine.observer_dead_seats.add(1)
        engine.human_action_type = "last_words"
        engine.human_action_options = {"message": "请留遗言"}
        engine.human_action_phase_id = "vote:1:2:last_words:8"
        own = build_visible_state_for_seat(engine, 1)
        other = build_visible_state_for_seat(engine, 2)
        self.assertEqual(own["human_action_type"], "last_words")
        self.assertEqual(own["human_action_phase_id"], "vote:1:2:last_words:8")
        self.assertIsNone(other["human_action_type"])
        engine.human_action_type = "scapegoat"
        engine.human_action_options = {"candidates": [2]}
        self.assertEqual(build_visible_state_for_seat(engine, 1)["human_action_type"], "scapegoat")

    def test_public_observer_does_not_receive_pending_details_or_private_logs(self):
        state = build_visible_state_for_seat(make_engine(), None)

        self.assertEqual(
            set(state),
            {
                "game_id",
                "phase",
                "day_count",
                "night_count",
                "paused",
                "task_failed",
                "winner",
                "end_reason",
                "viewer_mode",
                "players",
                "alive_seats",
                "logs",
                "waiting_for_human",
                "human_action_type",
                "human_action_options",
                "human_action_phase_id",
                "current_action_role",
                "current_action_message",
                "day_summary",
                "god_mode_enabled",
            },
        )
        self.assertIsNone(state["waiting_for_human"])
        self.assertFalse(state["task_failed"])
        self.assertEqual(state["viewer_mode"], "public")
        self.assertIsNone(state["human_action_type"])
        self.assertEqual(state["human_action_options"], {})
        self.assertIsNone(state["human_action_phase_id"])
        self.assertEqual(state["current_action_role"], "女巫")
        self.assertEqual(state["current_action_message"], "女巫请睁眼")
        self.assertEqual([log["content"] for log in state["logs"]], ["public"])
        self.assertNotIn("role", state["players"][0])
        self.assertNotIn("camp", state["players"][0])
        self.assertNotIn("seat_secrets", state)
        self.assertNotIn("god_mode_password", state)
        self.assertNotIn("night_kill_target", state)

    def test_task_failure_flag_is_visible_without_private_error_details(self):
        engine = make_engine()
        engine.task_failed = True
        public = build_visible_state_for_seat(engine, None)
        player = build_visible_state_for_seat(engine, 1)

        self.assertTrue(public["task_failed"])
        self.assertTrue(player["task_failed"])
        self.assertNotIn("task_failure", public)

    def test_only_waiting_seat_receives_pending_contract(self):
        engine = make_engine()

        owner = build_visible_state_for_seat(engine, 1)
        other = build_visible_state_for_seat(engine, 2)

        self.assertEqual(owner["human_action_type"], "witch_heal")
        self.assertEqual(owner["viewer_mode"], "player")
        self.assertEqual(owner["waiting_for_human"], 1)
        self.assertEqual(owner["human_action_options"], {"victim": 2, "candidates": [2]})
        self.assertEqual(owner["human_action_phase_id"], "night:1:2:witch_heal:7")
        self.assertEqual(owner["current_action_role"], "女巫")
        self.assertEqual(owner["current_action_message"], "女巫请睁眼")
        self.assertIsNone(other["waiting_for_human"])
        self.assertIsNone(other["human_action_type"])
        self.assertEqual(other["human_action_options"], {})
        self.assertIsNone(other["human_action_phase_id"])
        self.assertEqual(other["current_action_role"], "女巫")
        self.assertEqual(other["current_action_message"], "女巫请睁眼")
        self.assertEqual(
            [log["content"] for log in owner["logs"]],
            ["public", "seat one", "lover pair"],
        )
        self.assertEqual(
            [log["content"] for log in other["logs"]],
            ["public", "wolf team"],
        )

        dead = build_visible_state_for_seat(engine, 4)
        self.assertEqual(dead["viewer_mode"], "afterlife")
        self.assertEqual([log["content"] for log in dead["logs"]], ["public", "dead chat"])

    def test_private_role_projection_is_limited_to_requested_seat(self):
        engine = make_engine()

        witch = build_private_player_view(engine, 1)
        wolf = build_private_player_view(engine, 2)

        self.assertEqual(witch["role"], Role.WITCH.value)
        self.assertEqual(witch["lover"], 3)
        self.assertNotIn("wolf_peers", witch)
        self.assertEqual(wolf["role"], Role.WOLF.value)
        self.assertEqual(wolf["wolf_peers"], [3])
        self.assertNotIn("lover", wolf)

    def test_lover_private_projection_obeys_seat_and_role_visibility_rules(self):
        engine = make_engine()
        engine.config["rules"] = {
            "lovers": {
                "know_each_other_seat": False,
                "reveal_role_to_each_other": True,
            }
        }

        hidden = build_private_player_view(engine, 1)

        self.assertTrue(hidden["lover_hidden"])
        self.assertNotIn("lover", hidden)
        self.assertNotIn("lover_role", hidden)

        engine.config["rules"]["lovers"]["know_each_other_seat"] = True
        revealed = build_private_player_view(engine, 1)

        self.assertEqual(revealed["lover"], 3)
        self.assertEqual(revealed["lover_role"], Role.WOLF.value)

    async def test_emit_state_targets_each_seat_with_its_own_projection(self):
        engine = make_engine()
        emitted = []

        async def capture(event, data, to_seat=None):
            emitted.append({"event": event, "data": data, "to_seat": to_seat})

        engine.set_broadcast(capture)
        await engine.emit_state()

        self.assertEqual([item["to_seat"] for item in emitted], [1, 2, 3, 4])
        by_seat = {item["to_seat"]: item["data"] for item in emitted}
        self.assertEqual(by_seat[1]["human_action_options"]["victim"], 2)
        self.assertEqual(by_seat[1]["current_action_role"], "女巫")
        self.assertIsNone(by_seat[2]["waiting_for_human"])
        self.assertEqual(by_seat[2]["human_action_options"], {})
        self.assertEqual(by_seat[2]["current_action_role"], "女巫")
        self.assertFalse(any(item["to_seat"] is None for item in emitted))


if __name__ == "__main__":
    unittest.main()
