import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.domain.catalog import Camp, Role
from app.domain.engine import GameEngine, GamePhase, Player
from app.domain.night.resolution import (
    append_unique_deaths,
    build_night_announcement,
    build_night_settlement_events,
    should_apply_wolf_kill,
)


class GameNightResolutionTests(unittest.TestCase):
    def test_should_apply_wolf_kill(self):
        self.assertTrue(should_apply_wolf_kill(3, healed=False, guarded=None))
        self.assertFalse(should_apply_wolf_kill(None, healed=False, guarded=None))
        self.assertFalse(should_apply_wolf_kill(3, healed=True, guarded=None))
        self.assertFalse(should_apply_wolf_kill(3, healed=False, guarded=3))

    def test_append_unique_deaths(self):
        deaths = [4]
        append_unique_deaths(deaths, [2, 4, 5])

        self.assertEqual(deaths, [4, 2, 5])

    def test_build_night_events_applies_guard_and_heal_before_settlement(self):
        engine = GameEngine("test-night-blocked-events", {})
        engine.night_kill_target = 3
        engine.night_healed = True
        self.assertEqual(build_night_settlement_events(engine), [])

        engine.night_healed = False
        engine.night_guarded = 3
        self.assertEqual(build_night_settlement_events(engine), [])

    def test_build_night_events_carries_wolf_and_witch_sources(self):
        engine = GameEngine("test-night-event-sources", {})
        engine.night_count = 2
        engine.night_kill_target = 3
        engine.night_poisoned = 5
        engine.players = {
            1: Player(seat=1, role=Role.WITCH, camp=Camp.GOOD),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD),
            5: Player(seat=5, role=Role.WOLF, camp=Camp.WOLF),
        }

        events = build_night_settlement_events(engine)

        self.assertEqual(len(events), 2)
        self.assertEqual(events[0].target, 3)
        self.assertEqual(events[0].reason, "wolf_kill")
        self.assertIsNone(events[0].source_seat)
        self.assertEqual(events[0].source_role, Role.WOLF.value)
        self.assertEqual(events[0].context, {"healed": False, "guarded": None})
        self.assertEqual(events[1].target, 5)
        self.assertEqual(events[1].reason, "poison")
        self.assertEqual(events[1].source_seat, 1)
        self.assertEqual(events[1].source_role, Role.WITCH.value)
        self.assertEqual(events[1].context, {"night": 2})

    def test_build_night_announcement_with_deaths(self):
        payload = build_night_announcement(3, [5, 2])

        self.assertEqual(payload["type"], "death")
        self.assertEqual(payload["content"], "第3天：天亮了，昨晚2、5号死亡")
        self.assertEqual(payload["meta"], {"deaths": [2, 5]})

    def test_build_night_announcement_for_peaceful_night(self):
        payload = build_night_announcement(2, [])

        self.assertEqual(payload["type"], "phase")
        self.assertEqual(payload["content"], "第2天：天亮了，昨晚是平安夜")
        self.assertIsNone(payload["meta"])


class GameNightResolutionFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_resolve_night_skips_settlement_when_wolf_kill_is_blocked(self):
        engine = GameEngine("test-night-peace", {})
        engine.phase = GamePhase.NIGHT
        engine.day_count = 1
        engine.night_kill_target = 3
        engine.night_healed = True
        calls = []

        async def fake_settle(events):
            calls.append(events)
            return []

        engine.settle_elimination_events = fake_settle  # type: ignore[method-assign]

        await engine.resolve_night()

        self.assertEqual(calls, [])
        self.assertEqual(engine.phase, GamePhase.DAY)
        self.assertEqual(engine.day_count, 2)
        self.assertEqual(engine.logs[-1]["type"], "phase")
        self.assertIn("平安夜", engine.logs[-1]["content"])

    async def test_resolve_night_submits_one_batch_and_announces_full_chain(self):
        engine = GameEngine("test-night-deaths", {})
        engine.phase = GamePhase.NIGHT
        engine.day_count = 1
        engine.night_count = 1
        engine.night_kill_target = 3
        engine.night_poisoned = 5
        engine.players = {
            1: Player(seat=1, role=Role.WITCH, camp=Camp.GOOD),
            3: Player(seat=3, role=Role.VILLAGER, camp=Camp.GOOD),
            5: Player(seat=5, role=Role.WOLF, camp=Camp.WOLF),
        }
        calls = []

        async def fake_settle(events):
            calls.append(events)
            return [3, 4, 5]

        engine.settle_elimination_events = fake_settle  # type: ignore[method-assign]

        await engine.resolve_night()

        self.assertEqual(len(calls), 1)
        self.assertEqual([(event.target, event.reason) for event in calls[0]], [(3, "wolf_kill"), (5, "poison")])
        self.assertEqual(engine.phase, GamePhase.DAY)
        self.assertEqual(engine.day_count, 2)
        self.assertEqual(engine.logs[-1]["type"], "death")
        self.assertEqual(engine.logs[-1]["meta"]["deaths"], [3, 4, 5])
        self.assertIn("3、4、5号死亡", engine.logs[-1]["content"])


if __name__ == "__main__":
    unittest.main()
