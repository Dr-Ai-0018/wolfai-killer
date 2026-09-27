import pathlib
import sys
import unittest
from unittest.mock import patch


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.phantom import pick_random_candidate, run_phantom_role_action
from app.domain.catalog import Camp, Role
from app.domain.engine.controller import Controller
from app.domain.engine import GameEngine, GamePhase, Player


class DummyRolePlayer:
    def __init__(self, alive: bool, is_human: bool):
        self.alive = alive
        self.is_human = is_human


class DummyEngine:
    paused = False
    phase = type("Phase", (), {"value": "night"})()


class GamePhantomTests(unittest.IsolatedAsyncioTestCase):
    async def test_dead_original_human_observer_waits_without_ai_decision(self):
        guard = Player(
            seat=4,
            role=Role.GUARD,
            camp=Camp.GOOD,
            controller=Controller.OBSERVER_DEAD,
            initial_is_human=True,
            alive=False,
        )
        self.assertFalse(guard.is_human)
        self.assertIsNone(guard.personality)
        engine = GameEngine("dead-guard-observer", {"api": {}})
        engine.phase = GamePhase.NIGHT
        engine.night_count = 2
        engine.players = {
            4: guard,
            5: Player(seat=5, role=Role.VILLAGER, camp=Camp.GOOD),
            6: Player(seat=6, role=Role.WOLF, camp=Camp.WOLF),
        }
        calls = []

        async def fake_sleep(_engine, duration):
            calls.append(duration)

        with patch("app.domain.phantom.random.uniform", return_value=17.0) as pick_delay, \
                patch("app.domain.phantom.resumable_sleep", side_effect=fake_sleep), \
                patch.object(engine, "generate_ai_guard_action", side_effect=AssertionError("原真人不能调用 AI")):
            await engine.guard_action_with_phantom()

        pick_delay.assert_called_once_with(5.0, 30.0)
        self.assertEqual(calls, [17.0])
        self.assertIsNone(engine.night_guarded)
        self.assertEqual(engine.phantom_actions, [])

    async def test_run_phantom_role_action_handles_missing_live_dead_ai_and_dead_human(self):
        calls: list[str] = []

        async def live_action():
            calls.append("live")

        async def dead_ai_action():
            calls.append("dead_ai")

        async def fake_sleep(*_args, **_kwargs):
            return None

        engine = DummyEngine()
        with patch("app.domain.phantom.resumable_sleep", side_effect=fake_sleep):
            exists = await run_phantom_role_action(engine, None, (1.0, 2.0), live_action, dead_ai_action)
            self.assertFalse(exists)
            self.assertEqual(calls, [])

            exists = await run_phantom_role_action(engine, DummyRolePlayer(alive=True, is_human=False), (1.0, 2.0), live_action, dead_ai_action)
            self.assertTrue(exists)
            self.assertEqual(calls, ["live"])

            exists = await run_phantom_role_action(engine, DummyRolePlayer(alive=False, is_human=False), (1.0, 2.0), live_action, dead_ai_action)
            self.assertTrue(exists)
            self.assertEqual(calls, ["live", "dead_ai"])

            exists = await run_phantom_role_action(engine, DummyRolePlayer(alive=False, is_human=True), (1.0, 2.0), live_action, dead_ai_action)
            self.assertTrue(exists)
            self.assertEqual(calls, ["live", "dead_ai"])

    def test_pick_random_candidate_returns_none_for_empty_candidates(self):
        self.assertIsNone(pick_random_candidate([]))

    async def test_run_phantom_role_action_can_execute_dead_ai_side_effects(self):
        state = {"summary": None}

        async def live_action():
            state["summary"] = "live"

        async def dead_ai_action():
            state["summary"] = "heal;poison"

        exists = await run_phantom_role_action(
            DummyEngine(),
            DummyRolePlayer(alive=False, is_human=False),
            (1.0, 2.0),
            live_action,
            dead_ai_action,
        )

        self.assertTrue(exists)
        self.assertEqual(state["summary"], "heal;poison")
